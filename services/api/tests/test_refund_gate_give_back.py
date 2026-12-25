"""A refused refund gives its escrow claim back, and never drains escrow it lost (#1623).

The claim itself (``release_unused_refund_gate``) is proven on Postgres in
``test_cod_booking_pg``; here: that ``execute_refund`` calls it on every refusal, and only
then.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.escrow.order_money_gate import OrderMoneyGateError, RefundGateDecision
from app.services.refunds import execute as execute_mod
from tests.test_refund_cumulative_cap import PAID, _active, _env, _refund, _summary
from tests.test_refunds import ORDER_ID, FakeServiceClient, FakeSupabaseClient, _seed_order


@pytest.fixture(autouse=True)
def _payouts_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYOUTS_ENABLED", "true")


def _setup() -> tuple[FakeSupabaseClient, FakeServiceClient]:
    fake = FakeSupabaseClient()
    _seed_order(fake)
    return fake, FakeServiceClient(fake)


def test_a_refund_above_the_held_escrow_gives_the_claim_back() -> None:
    fake, service = _setup()
    with (
        _env(fake, _summary(charge=1_000)),
        patch.object(execute_mod, "release_unused_refund_gate") as give_back,
    ):
        with pytest.raises(AppError) as exc:
            _refund(service, "dispute-1")
    assert exc.value.code == "refund_exceeds_escrow"
    give_back.assert_called_once_with(ORDER_ID)


def test_a_refund_above_the_paid_amount_gives_the_claim_back() -> None:
    fake, service = _setup()
    with (
        _env(fake, _summary(charge=PAID)),
        patch.object(execute_mod, "release_unused_refund_gate") as give_back,
    ):
        _refund(service, "return-1", items=60_000, delivery=0)
        give_back.assert_not_called()  # a refund that goes ahead keeps it
        with pytest.raises(AppError) as exc:
            _refund(service, "dispute-1")
    assert exc.value.code == "refund_exceeds_paid"
    give_back.assert_called_once_with(ORDER_ID)


def test_failing_to_give_the_claim_back_does_not_hide_the_refusal() -> None:
    fake, service = _setup()
    with (
        _env(fake, _summary(charge=1_000)),
        patch.object(
            execute_mod,
            "release_unused_refund_gate",
            side_effect=OrderMoneyGateError("gate_release_failed"),
        ),
    ):
        with pytest.raises(AppError) as exc:
            _refund(service, "dispute-1")
    assert exc.value.code == "refund_exceeds_escrow"


@pytest.mark.parametrize(
    "second",
    [
        OrderMoneyGateError("release_in_progress"),
        RefundGateDecision(phase="post_release", claimed=False),
    ],
)
def test_a_claim_lost_to_a_release_stops_the_refund_before_any_money_moves(
    second: object,
) -> None:
    """Another refused refund gave the shared claim back before our row was visible."""
    fake, service = _setup()
    gate = MagicMock(side_effect=[RefundGateDecision(phase="pre_release", claimed=True), second])
    with (
        _env(fake, _summary(charge=PAID)) as post,
        patch.object(execute_mod, "decide_refund_phase_under_gate", gate),
    ):
        with pytest.raises(AppError) as exc:
            _refund(service, "dispute-1")
    assert (exc.value.code, exc.value.http_status) == ("release_in_progress", 409)
    post.assert_not_called()
    assert _active(fake) == []
    assert fake.tables["payouts"].rows == []
