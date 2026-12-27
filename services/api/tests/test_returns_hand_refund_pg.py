"""Postgres-backed checks for cash-order hand refunds (Codex P0 review of #1608).

Real database, real locks, real sessions: the record and cancel transactions, the
cumulative cap, the delivery-claim hand-over, the two serialization triggers and the
admin-only refund table. Skipped when no Postgres is reachable.
"""

from __future__ import annotations

import dataclasses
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
from app.services.returns.park import park_return_for_hand_refund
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
VENDOR_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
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
    total: int = 100_000,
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
    reference: str | None = None,
    admin: str = ADMIN_ID,
    credit: int = 0,
    holds_claim: bool | None = None,
) -> hr.HandRefundRecord:
    # One transfer per return: by default each return gets a reference of its own.
    reference = reference or f"MM-{return_id}"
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
        holds_claim=(
            holds_claim
            if holds_claim is not None
            else _scalar(
                PgConn(resolve_db_url()),
                "SELECT delivery_refund_order_id IS NOT NULL FROM public.returns "
                f"WHERE id = '{return_id}';",
            )
            == "t"
        ),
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
    _commit(return_id, split)
    with pytest.raises(AppError) as exc:
        _commit(return_id, split, reference=f"OTHER-{return_id}")
    assert (exc.value.code, exc.value.http_status) == ("hand_refund_conflict", 409)
    assert _counts(db, return_id, order_id) == ("completed", 1, 1, 1)


def _race(*calls: object) -> list[object]:
    barrier = threading.Barrier(len(calls))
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
        lambda: _commit(return_id, split, reference=f"A-{return_id}"),
        lambda: _commit(return_id, split, reference=f"B-{return_id}"),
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


def _recorded_for_transfer(db: PgConn, reference: str) -> tuple[int, int]:
    """(returns, ngwee) recorded against one transfer, however its reference was typed."""
    row = _scalar(
        db,
        "SELECT count(*) || ',' || coalesce(sum(amount_ngwee), 0) "
        "FROM public.return_hand_refunds "
        "WHERE upper(regexp_replace(reference, '[^A-Za-z0-9]', '', 'g')) = "
        f"upper(regexp_replace('{reference}', '[^A-Za-z0-9]', '', 'g'));",
    )
    count, total = row.split(",")
    return int(count), int(total)


def _refunded_in_ledger(db: PgConn, *return_ids: str) -> int:
    """What the ledger says left the cash account for these returns."""
    keys = ", ".join(f"'return-{r}-hand-refund'" for r in return_ids)
    return int(
        _scalar(
            db,
            "SELECT coalesce(sum(p.amount_ngwee), 0) FROM public.ledger_postings p "
            "JOIN public.ledger_transactions t ON t.id = p.transaction_id "
            f"WHERE t.idempotency_key IN ({keys}) AND p.amount_ngwee > 0;",
        )
    )


@pytest.mark.parametrize("same_order", [True, False], ids=["one-order", "two-orders"])
@pytest.mark.parametrize("typed", ["{r}", " {r} ", "{l}", "{s}"], ids=["same", "sp", "case", "dot"])
def test_one_transfer_cannot_be_recorded_against_two_returns(
    db: PgConn, same_order: bool, typed: str
) -> None:
    order_id = _cash_order(db)
    other_order = order_id if same_order else _cash_order(db)
    first = _return(db, _first_item(db, order_id))
    second = _return(db, _item(db, other_order))
    transfer = f"MP{uuid.uuid4().hex[:12].upper()}"
    again = typed.format(r=transfer, l=transfer.lower(), s=f"{transfer[:4]}.{transfer[4:]}")

    _commit(first, _split(order_id), reference=transfer)
    ledger_after_first = _refunded_in_ledger(db, first, second)
    with pytest.raises(AppError) as exc:
        _commit(second, _split(other_order), reference=again)

    assert (exc.value.code, exc.value.http_status) == ("hand_refund_reference_used", 409)
    # Reconciliation: the transfer was 100,000 ngwee and that is all that is recorded for it.
    assert _recorded_for_transfer(db, transfer) == (1, 100_000)
    assert _refunded_in_ledger(db, first, second) == ledger_after_first
    assert _counts(db, first, order_id) == ("completed", 1, 1, 1)
    assert _counts(db, second, other_order) == ("awaiting_hand_refund", 0, 0, 0)

    # The second return is not stuck: its own transfer records normally.
    _commit(second, _split(other_order))
    assert _counts(db, second, other_order) == ("completed", 1, 1, 1)


@pytest.mark.parametrize("where", ["one-order", "two-orders", "two-shops"])
def test_two_sessions_cannot_record_one_transfer_against_two_returns(
    db: PgConn, where: str
) -> None:
    order_id = _cash_order(db)
    other_order = order_id if where == "one-order" else _cash_order(db)
    other_split = _split(other_order)
    if where == "two-shops":
        # Another shop: the per-shop lock no longer puts the two records in a row.
        ensure_vendor_ledger_accounts(VENDOR_B)
        db.run(f"UPDATE public.orders SET vendor_id = '{VENDOR_B}' WHERE id = '{other_order}';")
        other_split = dataclasses.replace(other_split, vendor_id=VENDOR_B)
    first = _return(db, _first_item(db, order_id))
    second = _return(db, _item(db, other_order))
    transfer = f"MP{uuid.uuid4().hex[:12].upper()}"
    out = _race(
        lambda: _commit(first, _split(order_id), reference=transfer),
        lambda: _commit(second, other_split, reference=transfer),
    )
    codes = sorted(
        "ok" if isinstance(o, hr.HandRefundRecord) else getattr(o, "code", "?") for o in out
    )
    assert codes == ["hand_refund_reference_used", "ok"], out
    assert _recorded_for_transfer(db, transfer) == (1, 100_000)
    states = sorted([_counts(db, first, order_id), _counts(db, second, other_order)])
    assert states == [("awaiting_hand_refund", 0, 0, 0), ("completed", 1, 1, 1)]


def test_a_second_record_waits_for_an_uncommitted_record_of_the_same_transfer(
    db: PgConn,
) -> None:
    """The second record starts while the first is still uncommitted: it must wait for it and
    then be refused, not slip through because it could not see the row yet."""
    order_id, other_order = _cash_order(db), _cash_order(db)
    first = _return(db, _first_item(db, order_id))
    second = _return(db, _first_item(db, other_order))
    transfer = f"MP{uuid.uuid4().hex[:12].upper()}"
    holder = threading.Thread(
        target=lambda: PgConn(db.dsn).run(
            "BEGIN; INSERT INTO public.return_hand_refunds "
            "(return_id, order_id, amount_ngwee, reference, msisdn, refunded_on, recorded_by) "
            f"VALUES ('{first}', '{order_id}', 100000, '{transfer}', '+260971234567', "
            f"current_date, '{ADMIN_ID}'); SELECT pg_sleep(1.5); COMMIT;"
        )
    )
    holder.start()
    time.sleep(0.5)
    with pytest.raises(AppError) as exc:
        _commit(second, _split(other_order), reference=transfer)
    holder.join()
    assert exc.value.code == "hand_refund_reference_used"
    assert _recorded_for_transfer(db, transfer) == (1, 100_000)
    assert _counts(db, second, other_order) == ("awaiting_hand_refund", 0, 0, 0)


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


# --- second Opus review: stale amount/claim, index preflight, stuck returns, credit --------


def test_a_record_prepared_before_a_sibling_cancel_is_refused_when_the_claim_moved(
    db: PgConn,
) -> None:
    """The amount, split and shop credit are worked out before the lock. Cancelling the
    sibling that held the delivery claim hands it to this return in between; committing the
    old item-only split would leave the claim on a return that never refunded the delivery."""
    order_id = _cash_order(db)
    first = _return(
        db, _first_item(db, order_id), delivery=5_000, claim_order=order_id, total=105_000
    )
    second = _return(db, _item(db, order_id), total=100_000)
    stale = _split(order_id)  # item-only: what `second` was owed when the admin opened it
    hr._cancel_in_db(
        return_id=first,
        order_id=order_id,
        reason="item never came back",
        admin_user_id=ADMIN_ID,
        request_id="req-c",
    )

    with pytest.raises(AppError) as exc:
        _commit(second, stale)

    assert (exc.value.code, exc.value.http_status) == ("hand_refund_return_changed", 409)
    assert _counts(db, second, order_id) == ("awaiting_hand_refund", 0, 0, 0)
    fresh = _split(order_id, delivery=5_000)  # reloaded: item + the delivery it now carries
    assert _commit(second, fresh, credit=5_000).status == "completed"


def test_a_shop_delivery_credit_posts_a_balanced_entry(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(
        db, _first_item(db, order_id), delivery=5_000, claim_order=order_id, total=105_000
    )
    record = _commit(ret, _split(order_id, delivery=5_000), credit=5_000)
    assert record.status == "completed"
    rows = _scalar(
        db,
        "SELECT coalesce(sum(p.amount_ngwee), 0)::text || ',' || count(*)::text "
        "FROM public.ledger_postings p JOIN public.ledger_transactions t "
        f"ON t.id = p.transaction_id WHERE t.idempotency_key = 'return-{ret}-hand-refund';",
    )
    total, count = rows.split(",")
    assert (int(total), int(count)) == (0, 4)  # balanced: shop net, commission, delivery, cash


def _insert_refund_for(db: PgConn, order_id: str, return_id: str, status: str) -> None:
    result = db.run(
        "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key) "
        f"VALUES ('{order_id}', 2, 1000, '{status}', 'return-{return_id}');"
    )
    assert result.ok, result.error


@pytest.mark.parametrize("stuck", ["requested", "approved"])
def test_an_admin_can_close_a_cash_return_stuck_as_requested_or_approved(
    db: PgConn, stuck: str
) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status=stuck)
    hr._cancel_in_db(
        return_id=ret,
        order_id=order_id,
        reason="refund never ran",
        admin_user_id=ADMIN_ID,
        request_id="req-s",
        prior_status=stuck,
    )
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "rejected"


def test_a_stuck_return_with_a_live_refund_cannot_be_closed_around_it(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="approved")
    _insert_refund_for(db, order_id, ret, "processing")
    with pytest.raises(AppError) as exc:
        hr._cancel_in_db(
            return_id=ret,
            order_id=order_id,
            reason="no",
            admin_user_id=ADMIN_ID,
            request_id="req-s",
            prior_status="approved",
        )
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "approved"


def _preflight_sql() -> str:
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[3]
        / "supabase/migrations/20261226100000_returns_hand_refund.sql"
    ).read_text()
    start = text.index("update public.returns r")
    end = text.index("-- One live return per order item")
    return text[start:end]


def _with_index_dropped(db: PgConn, body: object) -> None:
    db.run("DROP INDEX IF EXISTS public.returns_one_live_per_item_uidx;")
    try:
        body()  # type: ignore[operator]
    finally:
        db.run(
            "DELETE FROM public.returns WHERE id IN (SELECT id FROM public.returns r WHERE EXISTS "
            "(SELECT 1 FROM public.returns k WHERE k.order_item_id = r.order_item_id "
            "AND k.id <> r.id AND k.status IN ('requested','approved',"
            "'awaiting_hand_refund','completed')) AND r.status IN ('requested','approved',"
            "'awaiting_hand_refund','completed') AND r.status <> 'rejected');"
        )
        db.run(
            "CREATE UNIQUE INDEX IF NOT EXISTS returns_one_live_per_item_uidx "
            "ON public.returns (order_item_id) WHERE status IN "
            "('requested','approved','awaiting_hand_refund','completed');"
        )


def test_the_unique_index_preflight_closes_duplicate_requested_returns(db: PgConn) -> None:
    order_id = _cash_order(db)
    item = _first_item(db, order_id)
    seen: dict[str, str] = {}

    def body() -> None:
        old = _return(db, item, status="requested")
        new = _return(db, item, status="requested")
        seen.update(old=old, new=new)
        result = db.run(_preflight_sql())
        assert result.ok, result.error

    _with_index_dropped(db, body)
    statuses = {
        k: _scalar(db, f"SELECT status FROM public.returns WHERE id = '{v}';")
        for k, v in seen.items()
    }
    assert sorted(statuses.values()) == ["rejected", "requested"]  # one kept, one closed


def test_the_unique_index_preflight_stops_when_money_may_have_moved_twice(db: PgConn) -> None:
    order_id = _cash_order(db)
    item = _first_item(db, order_id)
    outcome: dict[str, object] = {}

    def body() -> None:
        _return(db, item, status="completed")
        _return(db, item, status="completed")
        outcome["result"] = db.run(_preflight_sql())

    _with_index_dropped(db, body)
    result = outcome["result"]
    assert not result.ok  # type: ignore[attr-defined]
    assert "returns_one_live_per_item" in (result.error or "")  # type: ignore[attr-defined]


def _refund_for_return(
    db: PgConn, order_id: str, return_id: str, status: str = "completed"
) -> None:
    result = db.run(
        "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key) "
        f"VALUES ('{order_id}', 2, 1000, '{status}', 'return-{return_id}-refund');"
    )
    assert result.ok, result.error


def test_the_preflight_keeps_the_requested_row_that_has_a_refund_behind_it(db: PgConn) -> None:
    """The newer duplicate is the one that was refunded: it must survive, the older closes."""
    order_id = _cash_order(db)
    item = _first_item(db, order_id)
    seen: dict[str, str] = {}

    def body() -> None:
        old = _return(db, item, status="requested")
        new = _return(db, item, status="requested")
        seen.update(old=old, new=new)
        _refund_for_return(db, order_id, new)
        result = db.run(_preflight_sql())
        assert result.ok, result.error

    _with_index_dropped(db, body)
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{seen['new']}';") == (
        "requested"
    )
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{seen['old']}';") == (
        "rejected"
    )


def test_the_preflight_stops_when_two_requested_rows_both_have_a_refund(db: PgConn) -> None:
    order_id = _cash_order(db)
    item = _first_item(db, order_id)
    outcome: dict[str, object] = {}

    def body() -> None:
        a = _return(db, item, status="requested")
        b = _return(db, item, status="requested")
        _refund_for_return(db, order_id, a)
        _refund_for_return(db, order_id, b)
        outcome["result"] = db.run(_preflight_sql())
        outcome["rows"] = _scalar(
            db,
            "SELECT count(*) FROM public.returns "
            f"WHERE order_item_id = '{item}' AND status = 'rejected';",
        )

    _with_index_dropped(db, body)
    result = outcome["result"]
    assert not result.ok  # type: ignore[attr-defined]
    assert "returns_one_live_per_item" in (result.error or "")  # type: ignore[attr-defined]
    # Nothing with money behind it was closed on the way to the stop.
    assert outcome["rows"] == "0"


def _hold_advisory_lock(db: PgConn, key_sql: str, seconds: float) -> threading.Thread:
    def hold() -> None:
        db.run(
            f"BEGIN; SELECT pg_advisory_xact_lock({key_sql}); SELECT pg_sleep({seconds}); COMMIT;"
        )

    thread = threading.Thread(target=hold)
    thread.start()
    time.sleep(0.4)  # the lock is held by now
    return thread


def test_recording_a_hand_refund_waits_for_a_payout_reservation_in_flight(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id))
    holder = _hold_advisory_lock(db, f"hashtext('vendor_payout_reserve:{VENDOR_A}')", 1.2)
    started = time.monotonic()
    _commit(ret, _split(order_id))
    waited = time.monotonic() - started
    holder.join()
    assert waited >= 0.6, f"hand refund did not wait for the payout reservation ({waited:.2f}s)"
    assert _counts(db, ret, order_id)[0] == "completed"


def test_cancelling_a_hand_refund_waits_for_a_payout_reservation_in_flight(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id))
    holder = _hold_advisory_lock(db, f"hashtext('vendor_payout_reserve:{VENDOR_A}')", 1.2)
    started = time.monotonic()
    hr._cancel_in_db(
        return_id=ret,
        order_id=order_id,
        reason="never came back",
        admin_user_id=ADMIN_ID,
        request_id="req-c",
        prior_status="awaiting_hand_refund",
    )
    waited = time.monotonic() - started
    holder.join()
    assert waited >= 0.6, f"cancel did not wait for the payout reservation ({waited:.2f}s)"


def test_an_automatic_refund_recheck_waits_for_a_hand_refund_in_flight(db: PgConn) -> None:
    from app.services.refunds import execute

    order_id = _cash_order(db)
    holder = _hold_advisory_lock(db, f"hashtext('order_escrow:{order_id}')", 1.2)
    started = time.monotonic()
    execute._wait_for_order_money_lock(order_id)
    waited = time.monotonic() - started
    holder.join()
    assert waited >= 0.6, f"refund re-check did not wait for the order lock ({waited:.2f}s)"


def test_a_record_prepared_with_the_claim_is_refused_when_the_claim_moved_away(
    db: PgConn,
) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), delivery=0, claim_order=None)
    with pytest.raises(AppError) as exc:
        _commit(ret, _split(order_id), credit=5_000, holds_claim=True)  # credit assumed the claim
    assert exc.value.code == "hand_refund_return_changed"
    assert _counts(db, ret, order_id)[:3] == ("awaiting_hand_refund", 0, 0)


def test_a_record_prepared_without_the_claim_is_refused_when_it_inherited_one(
    db: PgConn,
) -> None:
    """The sibling holding the claim was cancelled while this record was being prepared with
    no shop credit: committing would complete a claim-holding return without its credit."""
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), delivery=0, claim_order=order_id)
    with pytest.raises(AppError) as exc:
        _commit(ret, _split(order_id), credit=0, holds_claim=False)
    assert exc.value.code == "hand_refund_return_changed"


def test_a_record_that_loses_to_a_cancel_says_so_instead_of_claiming_a_conflict(
    db: PgConn,
) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="rejected")
    with pytest.raises(AppError) as exc:
        _commit(ret, _split(order_id))
    assert exc.value.code == "return_not_awaiting_hand_refund"
    assert "cancelled or changed" in exc.value.message


# --- payout freeze: only returns with no refund behind them (King, 18 Dec) ----------------


def _frozen(db: PgConn) -> int:
    from app.services.payouts.return_freeze import frozen_by_open_returns_ngwee

    return frozen_by_open_returns_ngwee(VENDOR_A)


def _seed_release(db: PgConn, order_id: str, net: int) -> None:
    from tests.test_release import ESCROW_ID, VENDOR_PAYABLE_ID

    txn = str(uuid.uuid4())
    result = db.run_script(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        "INSERT INTO public.ledger_transactions (id, kind, order_id, idempotency_key) "
        f"VALUES ('{txn}', 'release_to_vendor', '{order_id}', 'frz-rel-{order_id}'); "
        "INSERT INTO public.ledger_postings (transaction_id, account_id, amount_ngwee) VALUES "
        f"('{txn}', '{VENDOR_PAYABLE_ID}', {-net}), ('{txn}', '{ESCROW_ID}', {net}); COMMIT;"
    )
    assert result.ok, result.error


def test_a_return_with_no_refund_holds_the_shops_earnings(db: PgConn) -> None:
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), status="requested")
    assert _frozen(db) == before + 90_000
    assert db.run(f"UPDATE public.returns SET status = 'rejected' WHERE id = '{ret}';").ok
    assert _frozen(db) == before


def test_a_return_that_already_has_a_refund_does_not_hold_the_earnings(db: PgConn) -> None:
    """A change-of-mind return stays 'requested' after its refund: it must not freeze for ever."""
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), lane=2, status="requested")
    assert _frozen(db) == before + 90_000
    _refund_for_return(db, order_id, ret, status="completed")
    assert _frozen(db) == before


def test_a_stalled_refund_with_no_ledger_leg_keeps_the_earnings_held(db: PgConn) -> None:
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), lane=2, status="requested")
    _refund_for_return(db, order_id, ret, status="processing")
    assert _frozen(db) == before + 90_000  # nothing taken back from the shop yet
    refund_id = _scalar(
        db, f"SELECT id FROM public.refunds WHERE source_key = 'return-{ret}-refund';"
    )
    assert db.run(
        "INSERT INTO public.ledger_transactions (kind, order_id, idempotency_key, refund_id) "
        f"VALUES ('refund_lane2', '{order_id}', 'stall-{ret}', '{refund_id}');"
    ).ok
    assert _frozen(db) == before  # the ledger leg is posted: the refund owns the money


def test_a_failed_refund_does_not_release_the_hold(db: PgConn) -> None:
    order_id = _cash_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), lane=2, status="requested")
    _refund_for_return(db, order_id, ret, status="failed")
    assert _frozen(db) == before + 90_000


# --- the delivery claim is decided under the order lock (Codex re-review, P1-1608-B) ---


def _park(return_id: str, order_id: str, *, wants: bool = True, item: int = 100_000) -> None:
    park_return_for_hand_refund(
        return_id=return_id, order_id=order_id, wants_delivery=wants, item_ngwee=item
    )


def _claim(db: PgConn, return_id: str) -> str:
    return _scalar(
        db,
        f"SELECT coalesce(delivery_refund_order_id::text, '') FROM public.returns "
        f"WHERE id = '{return_id}';",
    )


def _fee(db: PgConn, return_id: str) -> dict[str, int]:
    fee: dict[str, int] = json.loads(
        _scalar(db, f"SELECT fee_breakdown::text FROM public.returns WHERE id = '{return_id}';")
    )
    return fee


def test_park_gives_the_first_return_the_delivery_claim(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested", delivery=5_000, total=105_000)
    _park(ret, order_id)
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == (
        "awaiting_hand_refund"
    )
    assert _claim(db, ret) == order_id
    assert _fee(db, ret)["delivery_ngwee"] == 5_000


def test_park_goes_item_only_when_a_sibling_already_holds_the_claim(db: PgConn) -> None:
    order_id = _cash_order(db)
    _return(db, _first_item(db, order_id), delivery=5_000, claim_order=order_id, total=105_000)
    second = _return(db, _item(db, order_id), status="requested", delivery=5_000, total=105_000)
    _park(second, order_id)
    assert _claim(db, second) == ""
    assert _fee(db, second) == {"delivery_ngwee": 0, "total_ngwee": 100_000}


def test_park_goes_item_only_when_an_earlier_refund_returned_the_delivery(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested", delivery=5_000, total=105_000)
    other = _return(db, _item(db, order_id), status="completed")
    db.run(
        "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key, breakdown) "
        f"VALUES ('{order_id}', 1, 105000, 'completed', 'return-{other}-refund', "
        "'{\"delivery_fee_ngwee\": 5000}'::jsonb);"
    )
    _park(ret, order_id)
    assert _claim(db, ret) == ""
    assert _fee(db, ret)["delivery_ngwee"] == 0


def test_park_refuses_a_return_that_is_no_longer_requested(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="rejected")
    with pytest.raises(AppError) as exc:
        _park(ret, order_id)
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "rejected"


def test_park_without_a_delivery_claim_changes_only_the_status(db: PgConn) -> None:
    order_id = _cash_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested", lane=2, total=100_000)
    _park(ret, order_id, wants=False)
    assert _claim(db, ret) == ""
    assert _fee(db, ret) == {"delivery_ngwee": 0, "total_ngwee": 100_000}


@pytest.mark.parametrize("round_", range(6))
def test_a_cancel_racing_a_sibling_accept_leaves_exactly_one_delivery_claim(
    db: PgConn, round_: int
) -> None:
    order_id = _cash_order(db)
    first = _return(
        db, _first_item(db, order_id), delivery=5_000, claim_order=order_id, total=105_000
    )
    second = _return(db, _item(db, order_id), status="requested", delivery=5_000, total=105_000)

    def cancel() -> str:
        hr._cancel_in_db(
            return_id=first,
            order_id=order_id,
            reason="race",
            admin_user_id=ADMIN_ID,
            request_id=None,
        )
        return "cancelled"

    results = _race(cancel, lambda: _park(second, order_id))
    assert not any(isinstance(r, AppError) for r in results), results
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{first}';") == "rejected"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{second}';") == (
        "awaiting_hand_refund"
    )
    # The remaining return carries the claim and the delivery fee, whichever ran first.
    assert _claim(db, second) == order_id
    assert _claim(db, first) == ""
    assert _fee(db, second) == {"delivery_ngwee": 5_000, "total_ngwee": 105_000}


def test_two_accepts_racing_for_one_delivery_fee_give_it_to_exactly_one(db: PgConn) -> None:
    order_id = _cash_order(db)
    a = _return(db, _first_item(db, order_id), status="requested", delivery=5_000, total=105_000)
    b = _return(db, _item(db, order_id), status="requested", delivery=5_000, total=105_000)
    results = _race(lambda: _park(a, order_id), lambda: _park(b, order_id))
    assert not any(isinstance(r, AppError) for r in results), results
    claims = [_claim(db, a), _claim(db, b)]
    assert sorted(claims) == ["", order_id]
    assert sorted([_fee(db, a)["delivery_ngwee"], _fee(db, b)["delivery_ngwee"]]) == [0, 5_000]


# --- a failed refund cannot freeze the shop's earnings for ever (P1-1608-C) ---


def _paid_order(db: PgConn) -> str:
    order_id = _cash_order(db)
    db.run(f"UPDATE public.orders SET cod = false WHERE id = '{order_id}';")
    return order_id


def _close_failed(ret: str, order_id: str, prior: str) -> None:
    hr._cancel_in_db(
        return_id=ret,
        order_id=order_id,
        reason="refund failed; closing",
        admin_user_id=ADMIN_ID,
        request_id="req-f",
        prior_status=prior,
        require_failed_refund=True,
    )


@pytest.mark.parametrize("stuck", ["requested", "approved"])
def test_an_admin_can_close_a_paid_order_return_whose_refund_failed(db: PgConn, stuck: str) -> None:
    order_id = _paid_order(db)
    ret = _return(db, _first_item(db, order_id), status=stuck)
    _insert_refund_for(db, order_id, ret, "failed")
    _close_failed(ret, order_id, stuck)
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "rejected"
    assert (
        _scalar(
            db,
            f"SELECT count(*) FROM public.audit_log WHERE entity_id = '{ret}' "
            "AND action = 'admin.returns.failed_refund_closed';",
        )
        == "1"
    )


def test_a_paid_order_return_with_no_failed_refund_cannot_be_closed_this_way(
    db: PgConn,
) -> None:
    order_id = _paid_order(db)
    ret = _return(db, _first_item(db, order_id), status="requested")
    with pytest.raises(AppError) as exc:
        _close_failed(ret, order_id, "requested")
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "requested"


def test_a_failed_refund_next_to_a_live_one_does_not_let_the_return_be_closed(
    db: PgConn,
) -> None:
    order_id = _paid_order(db)
    ret = _return(db, _first_item(db, order_id), status="approved")
    _insert_refund_for(db, order_id, ret, "failed")
    db.run(
        "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key) "
        f"VALUES ('{order_id}', 1, 1000, 'processing', 'return-{ret}-refund');"
    )
    with pytest.raises(AppError) as exc:
        _close_failed(ret, order_id, "approved")
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "approved"


def test_closing_the_return_ends_the_earnings_freeze(db: PgConn) -> None:
    order_id = _paid_order(db)
    _seed_release(db, order_id, 90_000)
    before = _frozen(db)
    ret = _return(db, _first_item(db, order_id), status="approved")
    _insert_refund_for(db, order_id, ret, "failed")
    assert _frozen(db) == before + 90_000  # a failed refund still holds the earnings
    _close_failed(ret, order_id, "approved")
    assert _frozen(db) == before


def test_a_refund_that_failed_ambiguously_does_not_let_the_return_be_closed(db: PgConn) -> None:
    """An ambiguous failure may have moved money: finance settles it, not this close."""
    order_id = _paid_order(db)
    ret = _return(db, _first_item(db, order_id), status="approved")
    db.run(
        "INSERT INTO public.refunds (order_id, lane, amount_ngwee, status, source_key, breakdown) "
        f"VALUES ('{order_id}', 1, 1000, 'failed', 'return-{ret}-refund', "
        '\'{"ledger_reversal": "manual_review_ambiguous_failure"}\'::jsonb);'
    )
    with pytest.raises(AppError) as exc:
        _close_failed(ret, order_id, "approved")
    assert exc.value.code == "return_transition_conflict"
    assert _scalar(db, f"SELECT status FROM public.returns WHERE id = '{ret}';") == "approved"
