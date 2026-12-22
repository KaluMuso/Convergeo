"""Unit tests for COD release fail-closed / heal / uncollected-refund block."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.escrow.order_money_gate import OrderMoneyGateError
from app.services.escrow.release_accounting import (
    ReleaseAccountingAmounts,
    ReleaseAccountingError,
)
from app.services.payments.cod import CodError, confirm_cod_collection
from app.services.refunds.execute import execute_refund


@pytest.fixture(autouse=True)
def _no_open_dispute() -> object:
    """Tests below assume no dispute and no door payment; the tests that care patch their own."""
    with (
        patch("app.services.escrow.release_accounting.order_has_open_dispute", return_value=False),
        patch("app.services.payments.cod.assert_door_payment_resolved"),
    ):
        yield


def test_confirm_cod_collection_blocks_when_gate_refunded() -> None:
    ctx = MagicMock()
    ctx.cod = True
    ctx.status = "delivered"
    ctx.collectable_ngwee = 100_000
    ctx.commission_snapshot = {"lines": [{"rate_bps": 800, "line_total_ngwee": 100_000}]}
    ctx.vendor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

    with (
        patch("app.services.payments.cod._load_cod_order", return_value=ctx),
        patch("app.services.payments.cod._assert_cod_order"),
        patch(
            "app.services.payments.cod._fetch_transaction_by_idempotency_key",
            return_value=None,
        ),
        patch(
            "app.services.payments.cod.release_blocked_reason",
            create=True,
            return_value=None,
        ),
        patch(
            "app.services.escrow.release_accounting.release_blocked_reason",
            return_value=None,
        ),
        patch(
            "app.services.escrow.release_accounting.compute_release_amounts",
            return_value=ReleaseAccountingAmounts(
                order_id="order-1",
                gross_ngwee=100_000,
                commission_ngwee=8_000,
                net_ngwee=92_000,
            ),
        ),
        patch(
            "app.services.escrow.order_money_gate.claim_release_gate",
            side_effect=OrderMoneyGateError("order_refunded"),
        ),
        patch("app.services.payments.cod.post_transaction") as post,
    ):
        with pytest.raises(CodError) as exc_info:
            confirm_cod_collection(
                order_id="11111111-1111-1111-1111-111111111111",
                actor_id="22222222-2222-2222-2222-222222222222",
                note="collect",
            )
    assert exc_info.value.code == "release_blocked"
    assert exc_info.value.details == {"reason": "order_refunded"}
    post.assert_not_called()


def test_confirm_cod_collection_blocks_invalid_snapshot() -> None:
    ctx = MagicMock()
    ctx.cod = True
    ctx.status = "delivered"
    ctx.collectable_ngwee = 100_000
    ctx.commission_snapshot = {}
    ctx.vendor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

    with (
        patch("app.services.payments.cod._load_cod_order", return_value=ctx),
        patch("app.services.payments.cod._assert_cod_order"),
        patch(
            "app.services.payments.cod._fetch_transaction_by_idempotency_key",
            return_value=None,
        ),
        patch(
            "app.services.escrow.release_accounting.release_blocked_reason",
            return_value=None,
        ),
        patch(
            "app.services.escrow.release_accounting.compute_release_amounts",
            side_effect=ReleaseAccountingError("invalid_commission_snapshot"),
        ),
        patch("app.services.payments.cod.post_transaction") as post,
    ):
        with pytest.raises(CodError) as exc_info:
            confirm_cod_collection(
                order_id="11111111-1111-1111-1111-111111111111",
                actor_id="22222222-2222-2222-2222-222222222222",
                note="collect",
            )
    assert exc_info.value.code == "invalid_commission_snapshot"
    post.assert_not_called()


def test_execute_refund_blocks_uncollected_cod(monkeypatch: pytest.MonkeyPatch) -> None:
    # COD guard is evaluated with payouts ON; the payouts-off refusal runs earlier
    # (tests/test_refund_payout_guard.py).
    monkeypatch.setenv("PAYOUTS_ENABLED", "true")
    service = MagicMock()
    with (
        patch(
            "app.services.refunds.execute._find_existing_refund",
            return_value=None,
        ),
        patch(
            "app.services.refunds.execute._fetch_order",
            return_value={
                "id": "11111111-1111-1111-1111-111111111111",
                "vendor_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "delivery_fee_ngwee": 0,
                "status": "delivered",
                "cod": True,
            },
        ),
        patch(
            "app.services.refunds.execute._order_item_total_ngwee",
            return_value=50_000,
        ),
        patch(
            "app.services.refunds.execute._cod_cash_collected",
            return_value=False,
        ),
        patch("app.services.refunds.execute.decide_refund_phase_under_gate") as gate,
    ):
        with pytest.raises(AppError) as exc_info:
            execute_refund(
                service_client=service,
                order_id="11111111-1111-1111-1111-111111111111",
                lane=1,
                customer_momo="0961111111",
            )
    assert exc_info.value.code == "cod_not_collected"
    gate.assert_not_called()


def _dispute_ctx() -> MagicMock:
    ctx = MagicMock()
    ctx.cod = True
    ctx.status = "delivered"
    ctx.collectable_ngwee = 100_000
    ctx.commission_snapshot = {"lines": [{"rate_bps": 800, "line_total_ngwee": 100_000}]}
    ctx.vendor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    return ctx


@pytest.mark.parametrize(
    ("dispute", "code", "status"),
    [
        (True, "release_held", 409),
        (ReleaseAccountingError("dispute_lookup_failed"), "dispute_lookup_failed", 503),
    ],
)
def test_confirm_cod_collection_refuses_open_or_unknown_dispute(
    dispute: object, code: str, status: int
) -> None:
    """Confirming cash would release the shop's net around an open dispute."""
    kwargs = (
        {"side_effect": dispute} if isinstance(dispute, Exception) else {"return_value": dispute}
    )
    with (
        patch("app.services.payments.cod._load_cod_order", return_value=_dispute_ctx()),
        patch("app.services.payments.cod._assert_cod_order"),
        patch(
            "app.services.payments.cod._fetch_transaction_by_idempotency_key",
            return_value=None,
        ),
        patch(
            "app.services.escrow.release_accounting.release_blocked_reason",
            return_value=None,
        ),
        patch("app.services.escrow.release_accounting.order_has_open_dispute", **kwargs),
        patch("app.services.payments.cod.post_transaction") as post,
    ):
        with pytest.raises(CodError) as exc_info:
            confirm_cod_collection(
                order_id="11111111-1111-1111-1111-111111111111",
                actor_id="22222222-2222-2222-2222-222222222222",
                note="collect",
            )
    assert exc_info.value.code == code
    assert exc_info.value.http_status == status
    post.assert_not_called()


_ORDER = "11111111-1111-1111-1111-111111111111"
_ACTOR = "22222222-2222-2222-2222-222222222222"


def _confirm_with(door_gate: MagicMock, *, existing_collect: str | None = None) -> MagicMock:
    """Run the confirmation up to the door gate and return the (unused) post mock."""
    with (
        patch("app.services.payments.cod._load_cod_order", return_value=_dispute_ctx()),
        patch("app.services.payments.cod._assert_cod_order"),
        patch(
            "app.services.payments.cod._fetch_transaction_by_idempotency_key",
            return_value=existing_collect,
        ),
        patch("app.services.escrow.release_accounting.release_blocked_reason", return_value=None),
        patch("app.services.payments.cod.assert_door_payment_resolved", door_gate),
        patch(
            "app.services.escrow.release_accounting.compute_release_amounts",
            side_effect=ReleaseAccountingError("stop here"),
        ),
        patch("app.services.payments.cod.post_transaction") as post,
    ):
        with pytest.raises(CodError):
            confirm_cod_collection(order_id=_ORDER, actor_id=_ACTOR, note="collect")
    return post


@pytest.mark.parametrize(
    ("code", "status"), [("door_payment_unresolved", 409), ("door_payment_lookup_failed", 503)]
)
def test_unresolved_or_unknown_door_payment_refuses_before_anything_posts(
    code: str, status: int
) -> None:
    from app.services.payments.cod_booking_guard import CodBookingGuardError

    gate = MagicMock(side_effect=CodBookingGuardError(code=code, message="m", http_status=status))
    with (
        patch("app.services.payments.cod._load_cod_order", return_value=_dispute_ctx()),
        patch("app.services.payments.cod._assert_cod_order"),
        patch("app.services.payments.cod._fetch_transaction_by_idempotency_key", return_value=None),
        patch("app.services.escrow.release_accounting.release_blocked_reason", return_value=None),
        patch("app.services.payments.cod.assert_door_payment_resolved", gate),
        patch("app.services.payments.cod.post_transaction") as post,
    ):
        with pytest.raises(CodBookingGuardError) as exc_info:
            confirm_cod_collection(order_id=_ORDER, actor_id=_ACTOR, note="collect")
    assert (exc_info.value.code, exc_info.value.http_status) == (code, status)
    post.assert_not_called()


def test_door_gate_runs_for_a_new_booking_but_not_when_only_finishing_one() -> None:
    new_gate = MagicMock()
    _confirm_with(new_gate, existing_collect=None)
    new_gate.assert_called_once_with(_ORDER)

    repair_gate = MagicMock()
    _confirm_with(repair_gate, existing_collect="txn-1")
    repair_gate.assert_not_called()


def test_dispute_opening_inside_the_release_transaction_is_a_409_not_a_payout() -> None:
    from app.services.ledger.engine import LedgerError

    ctx = _dispute_ctx()
    ctx.items_ngwee = 100_000
    ctx.delivery_fee_ngwee = 0
    ctx.fulfilment = "pickup"
    amounts = ReleaseAccountingAmounts(
        order_id=_ORDER, gross_ngwee=100_000, commission_ngwee=8_000, net_ngwee=92_000
    )

    def post(**kwargs: object) -> MagicMock:
        if str(kwargs["idempotency_key"]).startswith("cod-release-"):
            assert "order_escrow" in str(kwargs["precondition_sql"])
            raise LedgerError("ledger post failed: release_held_open_dispute")
        return MagicMock(id="txn-1", created=True)

    with (
        patch("app.services.payments.cod._load_cod_order", return_value=ctx),
        patch("app.services.payments.cod._assert_cod_order"),
        patch("app.services.payments.cod._fetch_transaction_by_idempotency_key", return_value=None),
        patch("app.services.escrow.release_accounting.release_blocked_reason", return_value=None),
        patch(
            "app.services.escrow.release_accounting.compute_release_amounts", return_value=amounts
        ),
        patch("app.services.escrow.order_money_gate.claim_release_gate"),
        patch("app.services.payments.cod.record_cod_receivable"),
        patch("app.services.payments.door.book_door_collection_for_order"),
        patch("app.services.payments.cod.post_transaction", side_effect=post),
        patch("app.services.payments.cod.revert_release_claim"),
        patch("app.services.payments.cod._record_collection_audit"),
        patch("app.services.payments.cod.capture_order_commission") as capture,
        patch("app.services.escrow.release_accounting.capture_order_delivery_fee"),
        patch("app.services.escrow.release_accounting.post_order_delivery_funding"),
    ):
        capture.return_value = MagicMock(posted_transaction_ids=())
        with pytest.raises(CodError) as exc_info:
            confirm_cod_collection(order_id=_ORDER, actor_id=_ACTOR, note="collect")
    assert (exc_info.value.code, exc_info.value.http_status) == ("release_held", 409)


def _guard_sql_runs(statuses: set[str]) -> None:
    from app.services.escrow.release_accounting import OPEN_DISPUTE_STATUSES
    from app.services.payments.cod_booking_guard import release_guard_sql

    sql = release_guard_sql(_ORDER, 1)
    assert "pg_advisory_xact_lock(hashtext('order_escrow:'" in sql
    for status in statuses:
        assert f"'{status}'" in sql
    assert statuses == set(OPEN_DISPUTE_STATUSES)


def test_release_guard_checks_every_open_dispute_status_under_the_order_lock() -> None:
    from app.services.escrow.release_accounting import OPEN_DISPUTE_STATUSES

    _guard_sql_runs(set(OPEN_DISPUTE_STATUSES))


def test_door_payment_lookup_failure_is_a_503_never_no_door_payment() -> None:
    from app.services.payments import cod_booking_guard as guard

    with patch.object(
        guard, "run_sql_script", return_value=MagicMock(ok=False, rows=[], error="x")
    ):
        with pytest.raises(guard.CodBookingGuardError) as exc_info:
            guard.assert_door_payment_resolved(_ORDER)
    assert (exc_info.value.code, exc_info.value.http_status) == ("door_payment_lookup_failed", 503)


@pytest.mark.parametrize(
    "row",
    [
        {"unsettled": 1},
        {"unknown": 1},
        {"open_exceptions": 1},
        {"live_attempts": 1},
    ],
)
def test_each_unresolved_door_state_refuses(row: dict[str, int]) -> None:
    import json

    from app.services.payments import cod_booking_guard as guard

    answer = MagicMock(ok=True, rows=[json.dumps({"sessions": 1, **row})], error=None)
    with patch.object(guard, "run_sql_script", return_value=answer):
        with pytest.raises(guard.CodBookingGuardError) as exc_info:
            guard.assert_door_payment_resolved(_ORDER)
    assert exc_info.value.code == "door_payment_unresolved"


def test_a_settled_or_absent_door_payment_passes() -> None:
    import json

    from app.services.payments import cod_booking_guard as guard

    clean = MagicMock(ok=True, rows=[json.dumps({"sessions": 0})], error=None)
    with patch.object(guard, "run_sql_script", return_value=clean):
        guard.assert_door_payment_resolved(_ORDER)


def _booking_patches(
    ctx: MagicMock, amounts: ReleaseAccountingAmounts, post: object, door_mm: bool
) -> tuple[Any, ...]:
    return (
        patch("app.services.payments.cod._load_cod_order", return_value=ctx),
        patch("app.services.payments.cod._assert_cod_order"),
        patch("app.services.payments.cod._fetch_transaction_by_idempotency_key", return_value=None),
        patch("app.services.escrow.release_accounting.release_blocked_reason", return_value=None),
        patch(
            "app.services.escrow.release_accounting.compute_release_amounts", return_value=amounts
        ),
        patch("app.services.escrow.order_money_gate.claim_release_gate"),
        patch("app.services.payments.cod.record_cod_receivable"),
        patch("app.services.payments.door.book_door_collection_for_order", return_value=door_mm),
        patch("app.services.payments.cod.post_transaction", side_effect=post),
        patch("app.services.payments.cod.revert_release_claim"),
        patch("app.services.payments.cod.capture_order_commission"),
        patch("app.services.escrow.release_accounting.capture_order_delivery_fee"),
        patch("app.services.escrow.release_accounting.post_order_delivery_funding"),
    )


def _run_booking(post: object, door_mm: bool = False) -> MagicMock:
    from contextlib import ExitStack

    ctx = _dispute_ctx()
    ctx.items_ngwee = 100_000
    ctx.delivery_fee_ngwee = 0
    ctx.fulfilment = "delivery"
    amounts = ReleaseAccountingAmounts(
        order_id=_ORDER, gross_ngwee=100_000, commission_ngwee=8_000, net_ngwee=92_000
    )
    with ExitStack() as stack:
        for p in _booking_patches(ctx, amounts, post, door_mm):
            stack.enter_context(p)
        audit = stack.enter_context(patch("app.services.payments.cod._record_collection_audit"))
        stack.enter_context(patch("app.services.orders.state.transition_order", create=True))
        stack.enter_context(patch("app.services.payments.cod.transition_order"))
        try:
            confirm_cod_collection(order_id=_ORDER, actor_id=_ACTOR, note="collect")
        finally:
            _run_booking.audit = audit  # type: ignore[attr-defined]
    return audit


def test_dispute_opening_inside_the_collection_transaction_posts_nothing_and_is_a_409() -> None:
    from app.services.ledger.engine import LedgerError

    posted: list[str] = []

    def post(**kwargs: object) -> MagicMock:
        key = str(kwargs["idempotency_key"])
        posted.append(key)
        if key.startswith("cod-collect-"):
            sql = str(kwargs["precondition_sql"])
            assert "order_escrow" in sql and "disputes" in sql
            raise LedgerError("ledger post failed: release_held_open_dispute")
        return MagicMock(id="txn-1", created=True)

    with pytest.raises(CodError) as exc_info:
        _run_booking(post)
    assert (exc_info.value.code, exc_info.value.http_status) == ("release_held", 409)
    assert not any(k.startswith("cod-release-") for k in posted)


@pytest.mark.parametrize(
    ("door_mm", "expected"), [(True, "mobile_money"), (False, "platform_courier")]
)
def test_audit_collector_is_the_rail_that_took_the_money(door_mm: bool, expected: str) -> None:
    audit = _run_booking(lambda **_: MagicMock(id="txn-1", created=True), door_mm=door_mm)
    assert audit.call_args.kwargs["collected_by"] == expected


def test_collection_guard_skips_a_replay_and_checks_every_open_dispute_status() -> None:
    from app.services.escrow.release_accounting import OPEN_DISPUTE_STATUSES
    from app.services.payments.cod_booking_guard import collection_guard_sql

    sql = collection_guard_sql(_ORDER)
    assert f"cod-collect-{_ORDER}" in sql and "RETURN;" in sql
    assert all(f"'{s}'" in sql for s in OPEN_DISPUTE_STATUSES)
