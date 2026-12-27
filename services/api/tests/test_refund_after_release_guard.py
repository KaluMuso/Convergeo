"""Admin/dispute refunds are refused once escrow was already released to the vendor."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from app.errors import AppError
from app.services.escrow.release_accounting import OrderReleaseLedgerSummary
from app.services.refunds.execute import RefundExecutionResult, RefundPhase, execute_refund
from tests.test_refund_execute import (
    CALLER_KEY,
    CUSTOMER_MOMO,
    ORDER_ID,
    FakeServiceClient,
    FakeSupabaseClient,
    IdempotentPostTransaction,
    _gate_decision_for_fake,
    _payouts_enabled,  # noqa: F401  (autouse fixture)
    _seed_order,
)
from tests.test_refund_provider_authority import refund_moves_in_fake

__all__ = ["refund_moves_in_fake"]

pytestmark = pytest.mark.usefixtures("refund_moves_in_fake")

_FULL_RELEASE = OrderReleaseLedgerSummary(
    order_id=ORDER_ID,
    charge_received_ngwee=105_000,
    commission_captured_ngwee=0,
    vendor_released_ngwee=105_000,
    refund_drained_ngwee=0,
)


_NO_RELEASE = OrderReleaseLedgerSummary(
    order_id=ORDER_ID,
    charge_received_ngwee=105_000,
    commission_captured_ngwee=0,
    vendor_released_ngwee=0,
    refund_drained_ngwee=0,
)


def _run(
    fake: FakeSupabaseClient,
    ledger: IdempotentPostTransaction,
    released: bool = True,
    **kwargs: object,
) -> RefundExecutionResult:
    with (
        patch("app.services.refunds.execute.post_transaction", ledger),
        patch(
            "app.services.refunds.execute.decide_refund_phase_under_gate",
            side_effect=_gate_decision_for_fake(fake),
        ),
        patch(
            "app.services.refunds.execute.summarize_order_release_ledger",
            return_value=_FULL_RELEASE if released else _NO_RELEASE,
        ),
        patch("app.services.refunds.execute.delivery_revenue_held_ngwee", return_value=0),
    ):
        return execute_refund(
            service_client=FakeServiceClient(fake),
            order_id=ORDER_ID,
            lane=1,
            customer_momo=CUSTOMER_MOMO,
            idempotency_key=CALLER_KEY,
            **kwargs,  # type: ignore[arg-type]
        )


def test_admin_refund_after_release_is_refused_and_ledger_untouched() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, released=True)
    ledger = IdempotentPostTransaction()
    with pytest.raises(AppError) as exc:
        _run(
            fake,
            ledger,
            dispute_id="11111111-2222-3333-4444-555555555555",
            override_service_booking_block=True,
            override_actor="admin-1",
        )
    assert exc.value.code == "refund_after_release_blocked"
    assert exc.value.http_status == 409
    assert ledger.keys == []
    assert fake.tables["refunds"].rows == []


def test_admin_refund_before_release_still_works() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, released=False)
    ledger = IdempotentPostTransaction()
    result = _run(
        fake, ledger, released=False, override_service_booking_block=True, override_actor="admin-1"
    )
    assert result.phase == RefundPhase.PRE_RELEASE
    assert len(ledger.keys) == 1


def test_return_lane_refund_after_release_keeps_clawback_path() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, released=True)
    ledger = IdempotentPostTransaction()
    result = _run(fake, ledger)
    assert result.phase == RefundPhase.POST_RELEASE
    assert ledger.keys == [f"{CALLER_KEY}-clawback"]
