"""Postgres-backed checks for cash-order hand refunds (Codex P0 review of #1608).

Real database, real locks, real sessions: the record and cancel transactions, the
cumulative cap, the delivery-claim hand-over, the two serialization triggers and the
admin-only refund table. Skipped when no Postgres is reachable.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import Generator
from datetime import date

import pytest
from app.errors import AppError
from app.services.ledger.engine import ensure_vendor_ledger_accounts
from app.services.returns import hand_refund as hr
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_release import (
    CUSTOMER_ID,
    VENDOR_A,
    _insert_order,
    seed_ledger_accounts,
)

ADMIN_ID = "99999999-9999-9999-9999-999999999999"
VENDOR_A_OWNER = "33333333-3333-3333-3333-333333333333"
VENDOR_B_OWNER = "44444444-4444-4444-4444-444444444444"
TODAY = date.today()


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    seed_ledger_accounts(conn)
    conn.run(
        f"INSERT INTO auth.users (id, email) VALUES ('{ADMIN_ID}', 'hr-admin@test.test') "
        "ON CONFLICT (id) DO NOTHING;"
    )
    ensure_vendor_ledger_accounts_for_test(conn)
    yield conn


def ensure_vendor_ledger_accounts_for_test(conn: PgConn) -> None:
    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = conn.dsn
    try:
        ensure_vendor_ledger_accounts(VENDOR_A)
    finally:
        if previous is None:
            os.environ.pop("SUPABASE_DB_URL", None)
        else:
            os.environ["SUPABASE_DB_URL"] = previous


@pytest.fixture(autouse=True)
def _db_url_env(db: PgConn) -> Generator[None, None, None]:
    previous = os.environ.get("SUPABASE_DB_URL")
    os.environ["SUPABASE_DB_URL"] = db.dsn
    yield
    if previous is None:
        os.environ.pop("SUPABASE_DB_URL", None)
    else:
        os.environ["SUPABASE_DB_URL"] = previous


def _scalar(db: PgConn, sql: str) -> str:
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows[-1] if result.rows else ""


def _cash_order(db: PgConn, *, collected: bool = True) -> str:
    order_id = str(uuid.uuid4())
    _insert_order(db, order_id=order_id, group_id=str(uuid.uuid4()), status="delivered")
    db.run(f"UPDATE public.orders SET cod = true WHERE id = '{order_id}';")
    if collected:
        db.run(
            "INSERT INTO public.ledger_transactions (kind, order_id, idempotency_key) "
            f"VALUES ('cod_collected', '{order_id}', 'cod-collect-{order_id}');"
        )
    return order_id


def _item(db: PgConn, order_id: str, *, price: int = 100_000) -> str:
    item_id = str(uuid.uuid4())
    result = db.run(
        "INSERT INTO public.order_items "
        "(id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot) "
        f"VALUES ('{item_id}', '{order_id}', 'product', 1, {price}, 'Extra item');"
    )
    assert result.ok, result.error
    return item_id


def _first_item(db: PgConn, order_id: str) -> str:
    return _scalar(db, f"SELECT id FROM public.order_items WHERE order_id = '{order_id}' LIMIT 1;")


def _return(
    db: PgConn,
    item_id: str,
    *,
    lane: int = 1,
    status: str = "awaiting_hand_refund",
    delivery: int = 0,
    claim_order: str | None = None,
    total: int = 0,
) -> str:
    return_id = str(uuid.uuid4())
    claim = f"'{claim_order}'" if claim_order else "NULL"
    fee = json.dumps({"delivery_ngwee": delivery, "total_ngwee": total})
    result = db.run(
        "INSERT INTO public.returns "
        "(id, order_item_id, lane, status, fee_breakdown, delivery_refund_order_id) "
        f"VALUES ('{return_id}', '{item_id}', {lane}, '{status}', '{fee}'::jsonb, {claim});"
    )
    assert result.ok, result.error
    return return_id


def _split(
    order_id: str,
    *,
    net: int = 90_000,
    commission: int = 10_000,
    delivery: int = 0,
    collectable: int = 200_000,
) -> hr._Split:
    return hr._Split(
        order_id=order_id,
        vendor_id=VENDOR_A,
        vendor_net=net,
        commission=commission,
        delivery=delivery,
        collectable=collectable,
    )


def _commit(
    return_id: str,
    split: hr._Split,
    *,
    reference: str = "MM-REF-1",
    admin: str = ADMIN_ID,
    credit: int = 0,
) -> hr.HandRefundRecord:
    amount = split.vendor_net + split.commission + split.delivery

    def replay() -> hr.HandRefundRecord:
        return hr._replay_or_conflict(
            return_id,
            amount_ngwee=amount,
            reference=reference,
            refunded_on=TODAY,
            momo_number="+260971234567",
            admin_user_id=admin,
        )

    return hr._commit_hand_refund(
        return_id=return_id,
        split=split,
        shop_credit=credit,
        amount_ngwee=amount,
        reference=reference,
        refunded_on=TODAY,
        momo_number="+260971234567",
        admin_user_id=admin,
        request_id="req-1",
        max_ngwee=amount,
        replay=replay,
    )


def _counts(db: PgConn, return_id: str, order_id: str) -> tuple[str, int, int, int]:
    status = _scalar(db, f"SELECT status FROM public.returns WHERE id = '{return_id}';")
    recorded = int(
        _scalar(
            db, f"SELECT count(*) FROM public.return_hand_refunds WHERE return_id = '{return_id}';"
        )
    )
    txns = int(
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE idempotency_key = 'return-{return_id}-hand-refund';",
        )
    )
    audits = int(
        _scalar(
            db,
            "SELECT count(*) FROM public.audit_log "
            f"WHERE entity_id = '{return_id}' "
            "AND action = 'admin.returns.hand_refund_recorded';",
        )
    )
    return status, recorded, txns, audits


def test_record_writes_ledger_status_refund_row_and_audit_together(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    result = _commit(return_id, _split(order_id))
    assert result.replayed is False
    assert _counts(db, return_id, order_id) == ("completed", 1, 1, 1)
    request = _scalar(
        db, f"SELECT request_id FROM public.audit_log WHERE entity_id = '{return_id}';"
    )
    assert request == "req-1"


def test_identical_retry_succeeds_without_posting_again(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    split = _split(order_id)
    _commit(return_id, split)
    again = _commit(return_id, split)
    assert again.replayed is True
    assert _counts(db, return_id, order_id) == ("completed", 1, 1, 1)


def test_conflicting_retry_is_a_409(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    split = _split(order_id)
    _commit(return_id, split, reference="MM-REF-1")
    with pytest.raises(AppError) as exc:
        _commit(return_id, split, reference="MM-REF-OTHER")
    assert (exc.value.code, exc.value.http_status) == ("hand_refund_conflict", 409)
    assert _counts(db, return_id, order_id) == ("completed", 1, 1, 1)


def _race(*calls: object) -> list[object]:
    barrier = threading.Barrier(len(calls))  # type: ignore[arg-type]
    out: list[object] = [None] * len(calls)

    def run(index: int, call: object) -> None:
        barrier.wait()
        try:
            out[index] = call()  # type: ignore[operator]
        except AppError as exc:
            out[index] = exc

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def test_two_sessions_recording_the_same_refund_post_once(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    split = _split(order_id)
    out = _race(lambda: _commit(return_id, split), lambda: _commit(return_id, split))
    assert all(isinstance(o, hr.HandRefundRecord) for o in out), out
    assert sorted(o.replayed for o in out if isinstance(o, hr.HandRefundRecord)) == [False, True]
    assert _counts(db, return_id, order_id) == ("completed", 1, 1, 1)


def test_two_sessions_with_different_refunds_one_wins_one_conflicts(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    split = _split(order_id)
    out = _race(
        lambda: _commit(return_id, split, reference="A"),
        lambda: _commit(return_id, split, reference="B"),
    )
    kinds = sorted(
        "ok" if isinstance(o, hr.HandRefundRecord) else getattr(o, "code", "?") for o in out
    )
    assert kinds == ["hand_refund_conflict", "ok"], out
    assert _counts(db, return_id, order_id)[1:] == (1, 1, 1)


def test_cumulative_hand_refunds_cannot_exceed_cash_collected(db: PgConn) -> None:
    order_id = _cash_order(db)
    first = _return(db, _first_item(db, order_id))
    second = _return(db, _item(db, order_id))
    tight = _split(order_id, net=90_000, commission=10_000, collectable=150_000)
    _commit(first, tight)
    with pytest.raises(AppError) as exc:
        _commit(second, tight)
    assert (exc.value.code, exc.value.http_status) == ("hand_refund_exceeds_collected", 409)
    assert _counts(db, second, order_id) == ("awaiting_hand_refund", 0, 0, 0)


def test_two_sessions_on_two_returns_cannot_together_pass_the_cap(db: PgConn) -> None:
    order_id = _cash_order(db)
    first = _return(db, _first_item(db, order_id))
    second = _return(db, _item(db, order_id))
    tight = _split(order_id, net=90_000, commission=10_000, collectable=150_000)
    out = _race(lambda: _commit(first, tight), lambda: _commit(second, tight))
    codes = sorted(
        "ok" if isinstance(o, hr.HandRefundRecord) else getattr(o, "code", "?") for o in out
    )
    assert codes == ["hand_refund_exceeds_collected", "ok"], out
    total = _scalar(
        db,
        f"SELECT coalesce(sum(amount_ngwee),0) FROM public.return_hand_refunds "
        f"WHERE order_id = '{order_id}';",
    )
    assert int(total) == 100_000


def test_no_hand_refund_before_the_cash_is_booked(db: PgConn) -> None:
    order_id = _cash_order(db, collected=False)
    return_id = _return(db, _first_item(db, order_id))
    with pytest.raises(AppError) as exc:
        _commit(return_id, _split(order_id))
    assert exc.value.code == "cod_not_collected"
    assert _counts(db, return_id, order_id) == ("awaiting_hand_refund", 0, 0, 0)


def test_audit_failure_rolls_back_ledger_status_and_refund_row(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    monkeypatch.setattr(
        hr, "_audit_insert_sql", lambda **_k: "INSERT INTO no_such_table VALUES (1);"
    )
    with pytest.raises(AppError) as exc:
        _commit(return_id, _split(order_id))
    assert exc.value.http_status == 503
    assert _counts(db, return_id, order_id) == ("awaiting_hand_refund", 0, 0, 0)


def test_ledger_failure_rolls_back_the_claim_and_status(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))

    def boom(**_kwargs: object) -> None:
        from app.services.ledger.engine import LedgerError

        raise LedgerError("ledger post failed: injected")

    monkeypatch.setattr(hr, "post_transaction", boom)
    with pytest.raises(AppError) as exc:
        _commit(return_id, _split(order_id))
    assert exc.value.http_status == 503
    assert _counts(db, return_id, order_id) == ("awaiting_hand_refund", 0, 0, 0)


def test_cancel_hands_the_delivery_claim_to_the_next_waiting_return(db: PgConn) -> None:
    order_id = _cash_order(db)
    first = _return(
        db, _first_item(db, order_id), delivery=5_000, claim_order=order_id, total=105_000
    )
    second = _return(db, _item(db, order_id), total=100_000)
    hr._cancel_in_db(
        return_id=first,
        order_id=order_id,
        reason="item never came back",
        admin_user_id=ADMIN_ID,
        request_id="req-c",
    )
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{first}';") == "rejected"
    assert (
        _scalar(
            db, f"SELECT delivery_refund_order_id IS NULL FROM public.returns WHERE id = '{first}';"
        )
        == "t"
    )
    assert (
        _scalar(db, f"SELECT delivery_refund_order_id FROM public.returns WHERE id = '{second}';")
        == order_id
    )
    fee = json.loads(
        _scalar(db, f"SELECT fee_breakdown::text FROM public.returns WHERE id = '{second}';")
    )
    assert (fee["delivery_ngwee"], fee["total_ngwee"]) == (5_000, 105_000)
    assert (
        _scalar(
            db,
            f"SELECT count(*) FROM public.audit_log WHERE entity_id = '{first}' "
            "AND action = 'admin.returns.hand_refund_cancelled';",
        )
        == "1"
    )


def test_cancel_after_a_recorded_refund_is_refused(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    _commit(return_id, _split(order_id))
    with pytest.raises(AppError) as exc:
        hr._cancel_in_db(
            return_id=return_id,
            order_id=order_id,
            reason="late",
            admin_user_id=ADMIN_ID,
            request_id=None,
        )
    assert exc.value.code == "return_transition_conflict"
    assert _counts(db, return_id, order_id)[0] == "completed"


def test_cancel_and_record_racing_leave_one_consistent_outcome(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    split = _split(order_id)

    def cancel() -> str:
        hr._cancel_in_db(
            return_id=return_id,
            order_id=order_id,
            reason="race",
            admin_user_id=ADMIN_ID,
            request_id=None,
        )
        return "cancelled"

    _race(lambda: _commit(return_id, split), cancel)
    status, recorded, txns, audits = _counts(db, return_id, order_id)
    assert (status, recorded, txns, audits) in {("completed", 1, 1, 1), ("rejected", 0, 0, 0)}


def _hold_lock_then(
    db: PgConn, lock_expr: str, action_sql: str, hold_seconds: float = 2.0
) -> float:
    """Hold ``lock_expr`` in one session while a second session runs ``action_sql``.
    Returns how long the second session had to wait."""
    held = threading.Event()

    def holder() -> None:
        held.set()
        db.run(
            f"BEGIN; SELECT pg_advisory_xact_lock({lock_expr}); "
            f"SELECT pg_sleep({hold_seconds}); COMMIT;"
        )

    thread = threading.Thread(target=holder)
    thread.start()
    held.wait()
    time.sleep(0.6)  # let the holder take the lock first
    started = time.monotonic()
    result = db.run(action_sql)
    waited = time.monotonic() - started
    thread.join()
    assert result.ok, result.error
    return waited


def test_opening_a_return_waits_for_the_payout_reservation_lock(db: PgConn) -> None:
    order_id = _cash_order(db)
    item = _first_item(db, order_id)
    waited = _hold_lock_then(
        db,
        f"hashtext('vendor_payout_reserve:{VENDOR_A}')",
        "INSERT INTO public.returns (order_item_id, lane, status) "
        f"VALUES ('{item}', 1, 'requested');",
    )
    assert waited >= 1.0, (
        f"return opened without waiting for the payout reservation ({waited:.2f}s)"
    )


def test_opening_a_dispute_waits_for_the_order_money_lock(db: PgConn) -> None:
    order_id = _cash_order(db)
    waited = _hold_lock_then(
        db,
        f"hashtext('order_escrow:{order_id}')",
        "INSERT INTO public.disputes (id, order_id, opener_user_id, status) "
        f"VALUES ('{uuid.uuid4()}', '{order_id}', '{CUSTOMER_ID}', 'open');",
    )
    assert waited >= 1.0, f"dispute opened without waiting for the order lock ({waited:.2f}s)"


def test_buyers_and_shops_cannot_read_the_hand_refund_record(db: PgConn) -> None:
    order_id = _cash_order(db)
    return_id = _return(db, _first_item(db, order_id))
    _commit(return_id, _split(order_id))
    for user in (CUSTOMER_ID, VENDOR_A_OWNER, VENDOR_B_OWNER):
        read = db.run_as(
            "authenticated",
            "SELECT count(*) FROM public.return_hand_refunds;",
            user_id=user,
        )
        assert not read.ok or read.rows in ([], ["0"]), (user, read.rows, read.error)
        peek = db.run_as(
            "authenticated",
            f"SELECT msisdn FROM public.return_hand_refunds WHERE return_id = '{return_id}';",
            user_id=user,
        )
        assert "+260971234567" not in "".join(peek.rows), user
        write = db.run_as(
            "authenticated",
            "INSERT INTO public.return_hand_refunds (return_id, order_id, amount_ngwee, reference,"
            f" msisdn, refunded_on, recorded_by) VALUES (gen_random_uuid(), '{order_id}', 1, 'x',"
            f" '+260971234567', now()::date, '{user}');",
            user_id=user,
        )
        assert not write.ok, user


def test_the_returns_table_no_longer_carries_the_payer_details(db: PgConn) -> None:
    cols = _scalar(
        db,
        "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name = 'returns' AND column_name LIKE 'hand_refund%';",
    )
    assert cols == "0"
