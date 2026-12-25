"""Postgres-backed checks for booking the cash of a delivered cash order (Codex P0s, #1624).

Real database and real sessions: an unresolved door payment refuses the booking, a lookup
that fails refuses it too, a dispute opening races the release under one order lock, a
half-finished booking is detected and repaired once, and a missing audit is recreated once.
Skipped when no Postgres is reachable.
"""

# ruff: noqa: F811
from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from app.errors import AppError
from app.services.escrow import release_accounting
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.payments import cod, door
from app.services.payments import cod_booking_guard as guard
from app.services.payments.cod import cod_booking_status, confirm_cod_collection
from tests.rls.conftest import PgConn
from tests.test_cod import (  # noqa: F401
    CUSTOMER_ID,
    _insert_cod_order,
    _snapshot_line,
    db,
    db_url_env,
)
from tests.test_pay_at_door import (  # noqa: F401  (fixtures and helpers)
    ADMIN_ID,
    _at_door,
    _set_flag,
    env,
    flag_on,
)

SUBTOTAL = 100_000


def _cash_order(db: PgConn, *, delivery_fee: int = 0) -> str:
    order_id = str(uuid.uuid4())
    snapshot = {
        "lines": [_snapshot_line(category_key="default", rate_bps=800, line_total_ngwee=SUBTOTAL)]
    }
    _insert_cod_order(
        db,
        order_id=order_id,
        subtotal_ngwee=SUBTOTAL,
        delivery_fee_ngwee=delivery_fee,
        commission_snapshot=snapshot,
        status="delivered",
    )
    cod.record_cod_receivable(order_id=order_id)
    return order_id


def _scalar(db: PgConn, sql: str) -> str:
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows[-1] if result.rows else ""


def _txn_count(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE order_id = '{order_id}' AND kind <> 'cod_receivable_opened';",
        )
    )


def _audit_count(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            f"SELECT count(*) FROM public.audit_log WHERE entity_id = '{order_id}' "
            "AND action = 'cod.collection_confirmed';",
        )
    )


def _drop_audit(db: PgConn, order_id: str) -> None:
    """Simulate a crash that lost the audit row (the table is append-only to the app)."""
    result = db.run(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        f"DELETE FROM public.audit_log WHERE entity_id = '{order_id}' "
        "AND action = 'cod.collection_confirmed'; COMMIT;"
    )
    assert result.ok, result.error
    assert _audit_count(db, order_id) == 0


def _confirm(order_id: str) -> Any:
    return confirm_cod_collection(order_id=order_id, actor_id=ADMIN_ID, note="test")


@pytest.fixture(autouse=True)
def _db_env(db: PgConn, db_url_env: None) -> None:  # noqa: F811
    return None


# --- door payment: unresolved / unknown / failed lookup -------------------------------


def test_an_order_with_no_door_payment_is_not_refused(db: PgConn) -> None:
    guard.assert_door_payment_resolved(_cash_order(db))


def test_an_arrived_but_unsettled_door_payment_refuses_the_booking(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    db.run(f"UPDATE public.orders SET status = 'delivered' WHERE id = '{order_id}';")

    with pytest.raises(AppError) as exc:
        _confirm(order_id)

    assert (exc.value.code, exc.value.http_status) == ("door_payment_unresolved", 409)
    assert _txn_count(db, order_id) == 0  # nothing booked


def test_a_door_payment_settled_in_cash_does_not_refuse(db: PgConn, flag_on: None) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    db.run(
        "UPDATE public.door_payment_sessions SET settled_via = 'cash', settled_at = now() "
        f"WHERE dispatch_request_id = '{dispatch_id}';"
    )
    guard.assert_door_payment_resolved(order_id)


def test_a_failed_door_lookup_refuses_with_503_never_assumes_no_door_payment(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://postgres:postgres@127.0.0.1:1/none")
    with pytest.raises(AppError) as exc:
        guard.assert_door_payment_resolved(order_id)
    assert (exc.value.code, exc.value.http_status) == ("door_payment_lookup_failed", 503)


# --- dispute vs release: one lock ------------------------------------------------------


def test_a_dispute_opening_during_the_booking_holds_the_release(db: PgConn) -> None:
    order_id = _cash_order(db)
    dispute_id = str(uuid.uuid4())
    started = threading.Event()

    def open_dispute() -> None:
        started.set()
        db.run(
            "BEGIN; INSERT INTO public.disputes (id, order_id, opener_user_id, status) "
            f"VALUES ('{dispute_id}', '{order_id}', '{CUSTOMER_ID}', 'open'); "
            "SELECT pg_sleep(1.5); COMMIT;"
        )

    thread = threading.Thread(target=open_dispute)
    thread.start()
    started.wait()
    time.sleep(0.5)  # the dispute insert is in flight and holds the order lock
    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    thread.join()

    assert (exc.value.code, exc.value.http_status) == ("release_held", 409)
    assert (
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE idempotency_key = 'cod-release-{order_id}';",
        )
        == "0"
    )  # the shop's earnings were not paid out around the dispute


def test_opening_a_dispute_waits_for_the_order_money_lock(db: PgConn) -> None:
    order_id = _cash_order(db)
    held = threading.Event()

    def holder() -> None:
        held.set()
        db.run(
            f"BEGIN; SELECT pg_advisory_xact_lock(hashtext('order_escrow:{order_id}')); "
            "SELECT pg_sleep(2); COMMIT;"
        )

    thread = threading.Thread(target=holder)
    thread.start()
    held.wait()
    time.sleep(0.6)
    started = time.monotonic()
    result = db.run(
        "INSERT INTO public.disputes (id, order_id, opener_user_id, status) "
        f"VALUES ('{uuid.uuid4()}', '{order_id}', '{CUSTOMER_ID}', 'open');"
    )
    waited = time.monotonic() - started
    thread.join()
    assert result.ok, result.error
    assert waited >= 1.0, f"dispute opened without waiting for the order lock ({waited:.2f}s)"


def test_a_dispute_opening_deadlocks_neither_with_an_order_transition_nor_the_release(
    db: PgConn,
) -> None:
    """transition_order takes orders FOR UPDATE, then the escrow lock; a dispute insert must
    queue behind it (row lock first), not grab the escrow lock and deadlock."""
    order_id = _cash_order(db)
    results: list[Any] = []

    def transition_like() -> None:
        results.append(
            db.run(
                "BEGIN; "
                f"SELECT 1 FROM public.orders WHERE id = '{order_id}' FOR UPDATE; "
                "SELECT pg_sleep(1.2); "
                f"SELECT pg_advisory_xact_lock(hashtext('order_escrow:{order_id}')); "
                "COMMIT;"
            )
        )

    thread = threading.Thread(target=transition_like)
    thread.start()
    time.sleep(0.4)  # the order row is locked; the escrow lock is not yet taken
    dispute = db.run(
        "INSERT INTO public.disputes (id, order_id, opener_user_id, status) "
        f"VALUES ('{uuid.uuid4()}', '{order_id}', '{CUSTOMER_ID}', 'open');"
    )
    thread.join()

    assert results[0].ok, results[0].error
    assert dispute.ok, dispute.error  # a deadlock would abort one of them


def _open_dispute_after_commission(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, order_id: str
) -> str:
    """Open a dispute once the collection and commission posted, before the shop release.

    That is the gap the release's own in-transaction dispute check exists for: the up-front
    check and the collection guard have both already passed.
    """
    dispute_id = str(uuid.uuid4())
    real_capture = cod.capture_order_commission

    def capture_then_dispute(**kwargs: Any) -> Any:
        captured = real_capture(**kwargs)
        opened = db.run(
            "INSERT INTO public.disputes (id, order_id, opener_user_id, status) "
            f"VALUES ('{dispute_id}', '{order_id}', '{CUSTOMER_ID}', 'open');"
        )
        assert opened.ok, opened.error
        return captured

    monkeypatch.setattr(cod, "capture_order_commission", capture_then_dispute)
    return dispute_id


def test_a_dispute_that_slips_in_before_the_release_does_not_wedge_later_refunds(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.escrow.order_money_gate import decide_refund_phase_under_gate

    order_id = _cash_order(db)
    _open_dispute_after_commission(db, monkeypatch, order_id)

    with pytest.raises(AppError) as exc:
        _confirm(order_id)

    assert (exc.value.code, exc.value.http_status) == ("release_held", 409)
    assert _collections(db, order_id) == 1  # the dispute landed after the collection
    assert _releases(db, order_id) == 0  # and the shop was not paid around it
    assert (
        _scalar(
            db,
            f"SELECT count(*) FROM public.order_money_gates WHERE order_id = '{order_id}' "
            "AND gate = 'release';",
        )
        == "0"
    )  # the claimed release gate was given back
    decision = decide_refund_phase_under_gate(order_id)  # must not raise release_in_progress
    assert decision.phase == "pre_release"


def _held_booking(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> str:
    """A cash order whose collection posted but whose shop payment a dispute held."""
    order_id = _cash_order(db)
    with monkeypatch.context() as patched:
        dispute = _open_dispute_after_commission(db, patched, order_id)
        with pytest.raises(AppError) as exc:
            _confirm(order_id)
    assert exc.value.code == "release_held"
    assert (_collections(db, order_id), _releases(db, order_id)) == (1, 0)
    assert db.run(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        f"DELETE FROM public.disputes WHERE id = '{dispute}'; COMMIT;"
    ).ok
    return order_id


def _collections(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE idempotency_key = 'cod-collect-{order_id}';",
        )
    )


def _releases(db: PgConn, order_id: str) -> int:
    return int(
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE order_id = '{order_id}' AND kind = 'release_to_vendor';",
        )
    )


def test_finishing_a_held_booking_cannot_pay_the_shop_a_second_time(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ops paid the shop by hand (another key) while the dispute held the release."""
    order_id = _held_booking(db, monkeypatch)
    ctx = cod._load_cod_order(order_id)
    amounts = release_accounting.compute_release_amounts(
        order_id=order_id, gross_ngwee=ctx.items_ngwee, commission_snapshot=ctx.commission_snapshot
    )
    post_transaction(
        idempotency_key=f"manual-release-{order_id}",
        template=LedgerTemplate.RELEASE_TO_VENDOR,
        order_id=order_id,
        net_ngwee=amounts.net_ngwee,
        vendor_id=ctx.vendor_id,
    )
    state = cod_booking_status(order_id)
    assert state is not None and "release" not in state.missing  # the shop is already paid

    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert (exc.value.code, exc.value.http_status) == ("release_not_payable", 409)
    assert _releases(db, order_id) == 1


def test_finishing_a_held_booking_cannot_release_more_than_escrow_holds(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A partial refund drained part of the held cash while the release was held."""
    order_id = _held_booking(db, monkeypatch)
    # Drain escrow by posting a real refund-shaped leg through the held-escrow formula.
    drain = str(uuid.uuid4())
    escrow = _scalar(db, "SELECT id FROM public.ledger_accounts WHERE kind = 'escrow' LIMIT 1;")
    cash = _scalar(
        db, "SELECT id FROM public.ledger_accounts WHERE kind = 'platform_cash' LIMIT 1;"
    )
    assert db.run(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        "INSERT INTO public.ledger_transactions (id, kind, order_id, idempotency_key) "
        f"VALUES ('{drain}', 'refund_lane2', '{order_id}', 'drain2-{order_id}'); "
        "INSERT INTO public.ledger_postings (transaction_id, account_id, amount_ngwee) VALUES "
        f"('{drain}', '{escrow}', 80000), ('{drain}', '{cash}', -80000); COMMIT;"
    ).ok

    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert exc.value.code == "release_not_payable"
    assert _releases(db, order_id) == 0


def test_cash_booked_early_on_a_shipped_order_is_not_finished_before_delivery(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)
    monkeypatch.setattr(
        cod, "capture_order_commission", lambda **_k: (_ for _ in ()).throw(RuntimeError("x"))
    )
    with pytest.raises(RuntimeError):
        _confirm(order_id)  # the collect row exists, the rest is missing
    assert db.run(f"UPDATE public.orders SET status = 'shipped' WHERE id = '{order_id}';").ok

    status = cod_booking_status(order_id)
    assert status is not None and status.state == "none"  # nothing to "finish" yet

    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert (exc.value.code, exc.value.http_status) == ("cod_invalid_status", 409)
    assert (
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE order_id = '{order_id}' "
            "AND kind IN ('commission_capture', 'release_to_vendor');",
        )
        == "0"
    )  # no commission or shop release before delivery


def _insert_attempt(db: PgConn, order_id: str, dispatch_id: str, status: str) -> None:
    result = db.run(
        "INSERT INTO public.door_payment_attempts (dispatch_request_id, order_id, "
        "amount_ngwee, phone_e164, operator, lenco_reference, status, initiated_role) "
        f"VALUES ('{dispatch_id}', '{order_id}', 1000, '+260971000001', 'mtn', "
        f"'ord-{uuid.uuid4()}', '{status}', 'system');"
    )
    assert result.ok, result.error


def _fail_dispatch(db: PgConn, dispatch_id: str) -> None:
    result = db.run(
        "UPDATE public.dispatch_requests SET status = 'failed', failed_at = now(), "
        f"failure_reason = 'no one home' WHERE id = '{dispatch_id}';"
    )
    assert result.ok, result.error


def test_an_old_failed_dispatch_with_an_unsettled_session_does_not_block_redelivery(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _fail_dispatch(db, dispatch_id)

    guard.assert_door_payment_resolved(order_id)  # the dead dispatch is not judged


def test_an_old_expired_prompt_on_a_dead_dispatch_still_blocks_until_the_provider_is_final(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "expired")
    _fail_dispatch(db, dispatch_id)
    assert db.run(
        "BEGIN; SET LOCAL session_replication_role = replica; "
        "UPDATE public.door_payment_attempts SET updated_at = now() - interval '30 days' "
        f"WHERE dispatch_request_id = '{dispatch_id}'; COMMIT;"
    ).ok

    with pytest.raises(AppError) as exc:  # age alone never resolves it
        guard.assert_door_payment_resolved(order_id)
    assert exc.value.code == "door_payment_unresolved"

    # A terminal provider result (the status query moved it expired -> failed) clears it.
    assert db.run(
        "UPDATE public.door_payment_attempts SET status = 'failed' "
        f"WHERE dispatch_request_id = '{dispatch_id}';"
    ).ok
    guard.assert_door_payment_resolved(order_id)


def test_a_failed_dispatch_that_saw_a_payment_attempt_still_blocks(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "expired")  # may still turn successful
    _fail_dispatch(db, dispatch_id)

    with pytest.raises(AppError) as exc:
        guard.assert_door_payment_resolved(order_id)
    assert exc.value.code == "door_payment_unresolved"


def test_a_successful_payment_on_a_session_settled_as_cash_blocks_for_review(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "successful")
    assert db.run(
        "UPDATE public.door_payment_sessions SET settled_via = 'cash', settled_at = now() "
        f"WHERE dispatch_request_id = '{dispatch_id}';"
    ).ok

    with pytest.raises(AppError) as exc:
        guard.assert_door_payment_resolved(order_id)
    assert exc.value.code == "door_payment_unresolved"


def test_a_failed_dispatch_whose_only_attempt_failed_does_not_block_a_cash_redelivery(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "failed")  # terminal: no money can arrive
    _fail_dispatch(db, dispatch_id)

    guard.assert_door_payment_resolved(order_id)


def test_a_cash_settled_session_with_a_leftover_expired_attempt_does_not_block(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "expired")
    assert db.run(
        "UPDATE public.door_payment_sessions SET settled_via = 'cash', settled_at = now() "
        f"WHERE dispatch_request_id = '{dispatch_id}';"
    ).ok

    guard.assert_door_payment_resolved(order_id)


def test_a_resolved_exception_clears_a_successful_payment_on_a_cash_session(
    db: PgConn, flag_on: None
) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "successful")
    assert db.run(
        "UPDATE public.door_payment_sessions SET settled_via = 'cash', settled_at = now() "
        f"WHERE dispatch_request_id = '{dispatch_id}';"
    ).ok
    with pytest.raises(AppError):
        guard.assert_door_payment_resolved(order_id)  # money taken twice: still blocks
    assert db.run(
        "INSERT INTO public.door_payment_exceptions (attempt_id, order_id, reason, "
        "expected_amount_ngwee, status, resolved_at, resolution_note) "
        f"SELECT id, order_id, 'already_settled', 1000, 'resolved', now(), 'refunded customer' "
        f"FROM public.door_payment_attempts WHERE dispatch_request_id = '{dispatch_id}';"
    ).ok

    guard.assert_door_payment_resolved(order_id)


def test_an_expired_attempt_on_an_unsettled_session_still_blocks(db: PgConn, flag_on: None) -> None:
    order_id, dispatch_id = _at_door(db)
    door.mark_arrived(dispatch_id=dispatch_id, actor_id=ADMIN_ID)
    _insert_attempt(db, order_id, dispatch_id, "expired")
    with pytest.raises(AppError) as exc:
        guard.assert_door_payment_resolved(order_id)
    assert exc.value.code == "door_payment_unresolved"


def _hold_order_row_then_escrow_lock(db: PgConn, order_id: str, out: list[Any]) -> None:
    out.append(
        db.run(
            "BEGIN; "
            f"SELECT 1 FROM public.orders WHERE id = '{order_id}' FOR UPDATE; "
            "SELECT pg_sleep(1.2); "
            f"SELECT pg_advisory_xact_lock(hashtext('order_escrow:{order_id}')); "
            "COMMIT;"
        )
    )


def test_the_release_and_refund_gates_take_the_order_row_before_the_escrow_lock(
    db: PgConn,
) -> None:
    """A transition holds orders FOR UPDATE then wants order_escrow: the gate claims must
    queue behind it on the row, not grab the escrow lock first and deadlock."""
    from app.services.escrow import order_money_gate as gates

    for claim in (gates.claim_release_gate, gates.decide_refund_phase_under_gate):
        order_id = _cash_order(db)
        results: list[Any] = []
        thread = threading.Thread(
            target=_hold_order_row_then_escrow_lock, args=(db, order_id, results)
        )
        thread.start()
        time.sleep(0.4)
        claim(order_id)  # a lock-order inversion would be a gate_lookup_failed (deadlock)
        thread.join()
        assert results[0].ok, results[0].error


def test_the_release_guard_precondition_returns_no_row(db: PgConn) -> None:
    order_id = _cash_order(db)
    result = db.run("BEGIN;\n" + guard.release_guard_sql(order_id, 1) + "\nCOMMIT;")
    assert result.ok, result.error
    assert [r for r in result.rows if r.strip()] == []


def test_a_remittance_reports_the_guard_reason_not_a_generic_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.logistics import custody
    from app.services.payments import cod

    monkeypatch.setattr(custody, "json_rows", lambda *a, **k: [{"order_id": "o-1"}])

    def refuse(**_: Any) -> Any:
        raise guard.CodBookingGuardError(
            code="door_payment_unresolved", message="unsettled", http_status=409
        )

    monkeypatch.setattr(cod, "confirm_cod_collection", refuse)
    assert custody.book_remitted_orders(remittance_id=str(uuid.uuid4()), actor_id=ADMIN_ID) == {
        "o-1": "door_payment_unresolved"
    }


# --- incomplete booking and idempotent repair -----------------------------------------


def test_a_crash_after_the_collection_leaves_an_incomplete_booking_that_repairs_once(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)
    real_capture = cod.capture_order_commission  # type: ignore[attr-defined]

    def crash(**_kwargs: Any) -> Any:
        raise RuntimeError("process died after the collection")

    monkeypatch.setattr(cod, "capture_order_commission", crash)
    with pytest.raises(RuntimeError):
        _confirm(order_id)
    monkeypatch.setattr(cod, "capture_order_commission", real_capture)

    status = cod_booking_status(order_id)
    assert status is not None and status.state == "incomplete"
    assert {"commission", "release"} <= set(status.missing)

    repaired = _confirm(order_id)  # same call, idempotent repair
    assert repaired.created is False
    after_first = _txn_count(db, order_id)
    final = cod_booking_status(order_id)
    assert final is not None and final.state == "complete"

    again = _confirm(order_id)
    assert again.created is False
    assert _txn_count(db, order_id) == after_first  # a second repair books nothing
    assert _audit_count(db, order_id) == 1


def test_a_booking_that_lost_only_its_audit_is_incomplete_until_repaired(
    db: PgConn,
) -> None:
    order_id = _cash_order(db)
    first = _confirm(order_id)
    assert first.created is True
    _drop_audit(db, order_id)
    status = cod_booking_status(order_id)
    assert status is not None and status.state == "incomplete"
    assert status.missing == ("audit",)
    _confirm(order_id)
    repaired = cod_booking_status(order_id)
    assert repaired is not None and repaired.state == "complete"


# --- audit recreated once --------------------------------------------------------------


def test_a_missing_audit_is_recreated_exactly_once(db: PgConn) -> None:
    order_id = _cash_order(db)
    _confirm(order_id)
    assert _audit_count(db, order_id) == 1
    _drop_audit(db, order_id)

    _confirm(order_id)
    _confirm(order_id)

    assert _audit_count(db, order_id) == 1


def test_two_sessions_confirming_together_book_and_audit_once(db: PgConn) -> None:
    order_id = _cash_order(db)
    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    def run() -> None:
        barrier.wait()
        try:
            outcomes.append(_confirm(order_id))
        except AppError as exc:
            outcomes.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not [o for o in outcomes if isinstance(o, Exception)], outcomes
    assert _audit_count(db, order_id) == 1
    assert (
        _scalar(
            db,
            "SELECT count(*) FROM public.ledger_transactions "
            f"WHERE idempotency_key = 'cod-collect-{order_id}';",
        )
        == "1"
    )


def test_an_audit_write_failure_fails_the_confirmation_loudly(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _cash_order(db)

    def broken(**_kwargs: Any) -> bool:
        raise guard.CodBookingGuardError(
            code="cod_collection_audit_failed", message="audit down", http_status=503
        )

    monkeypatch.setattr(guard, "ensure_collection_audit", broken)
    with pytest.raises(AppError) as exc:
        _confirm(order_id)
    assert exc.value.http_status == 503
    monkeypatch.undo()

    _confirm(order_id)  # the retry finishes it, with its audit
    assert _audit_count(db, order_id) == 1


@pytest.fixture(autouse=True)
def _restore_env() -> Generator[None, None, None]:
    previous = os.environ.get("SUPABASE_DB_URL")
    yield
    if previous is not None:
        os.environ["SUPABASE_DB_URL"] = previous
