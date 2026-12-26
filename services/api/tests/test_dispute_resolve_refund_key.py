"""Dispute resolve: optional admin refund_idempotency_key (qa-1 #1221), Postgres-free."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.disputes.service import resolve
from app.services.disputes.state import DisputeStatus
from app.services.escrow.release import ReleaseResult

DISPUTE_ID = "d1d1d1d1-d1d1-d1d1-d1d1-d1d1d1d1d1d1"
ORDER_ID = "70707070-7070-7070-7070-707070707070"
S = "app.services.disputes.service."


_RELEASED = ReleaseResult(order_id="o", outcome="released", reason="buyer_confirm_received")


def _run(
    decision: str,
    *,
    refund_key: str | None = None,
    execute_side_effect: Exception | None = None,
    partial: int | None = None,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    snapshot = SimpleNamespace(order_id=ORDER_ID, status=DisputeStatus.UNDER_REVIEW)
    execute = MagicMock(
        side_effect=execute_side_effect,
        return_value=SimpleNamespace(amount_ngwee=partial or 1),
    )
    ensure = MagicMock()
    transition = MagicMock()
    with (
        patch(S + "load_dispute_snapshot", return_value=snapshot),
        patch(S + "resolve_transition", return_value=object()),
        patch(S + "ensure_refund_allowed", ensure),
        patch(S + "resolve_operator_refund_destination", return_value=("260971234567", "mtn")),
        patch(S + "execute_refund", execute),
        patch(S + "_lane2_return_transport_for_partial", return_value=0),
        patch(S + "evaluate_and_release", return_value=_RELEASED),
        patch(S + "_refuse_refund_after_release"),
        patch(S + "assert_refund_not_by_hand"),
        patch(S + "transition_dispute", transition),
        patch(S + "_load_dispute_row", return_value=MagicMock()),
    ):
        resolve(
            MagicMock(),
            dispute_id=DISPUTE_ID,
            admin_user_id="66666666-6666-6666-6666-666666666666",
            decision=decision,  # type: ignore[arg-type]
            admin_decision="decided",
            partial_refund_ngwee=partial,
            refund_idempotency_key=refund_key,
        )
    return execute, ensure, transition


def _keys(execute: MagicMock, ensure: MagicMock) -> tuple[Any, Any]:
    return execute.call_args.kwargs["idempotency_key"], ensure.call_args.kwargs["idempotency_key"]


@pytest.mark.parametrize(
    ("decision", "suffix", "partial"),
    [("resolved_refund", "refund", None), ("resolved_partial", "partial", 5_000)],
)
def test_default_key_is_the_fixed_dispute_key(
    decision: str, suffix: str, partial: int | None
) -> None:
    execute, ensure, _ = _run(decision, partial=partial)
    expected = f"dispute-{DISPUTE_ID}-{suffix}"
    assert _keys(execute, ensure) == (expected, expected)


@pytest.mark.parametrize(
    ("decision", "partial"), [("resolved_refund", None), ("resolved_partial", 5_000)]
)
def test_custom_key_reaches_guard_and_execute(decision: str, partial: int | None) -> None:
    execute, ensure, _ = _run(decision, refund_key="dispute-redrive-0002", partial=partial)
    assert _keys(execute, ensure) == ("dispute-redrive-0002", "dispute-redrive-0002")


def test_failed_refund_refusal_keeps_dispute_open() -> None:
    err = AppError("refund_previous_failed_use_new_key", "failed", 409)
    execute = MagicMock(side_effect=err)
    transition = MagicMock()
    snapshot = SimpleNamespace(order_id=ORDER_ID, status=DisputeStatus.UNDER_REVIEW)
    with (
        patch(S + "load_dispute_snapshot", return_value=snapshot),
        patch(S + "resolve_transition", return_value=object()),
        patch(S + "ensure_refund_allowed"),
        patch(S + "resolve_operator_refund_destination", return_value=("260971234567", "mtn")),
        patch(S + "execute_refund", execute),
        patch(S + "_refuse_refund_after_release"),
        patch(S + "assert_refund_not_by_hand"),
        patch(S + "transition_dispute", transition),
        pytest.raises(AppError) as exc_info,
    ):
        resolve(
            MagicMock(),
            dispute_id=DISPUTE_ID,
            admin_user_id="66666666-6666-6666-6666-666666666666",
            decision="resolved_refund",
            admin_decision="decided",
        )
    assert exc_info.value.http_status == 409
    transition.assert_not_called()  # dispute not closed


def test_release_decision_ignores_refund_key() -> None:
    snapshot = SimpleNamespace(order_id=ORDER_ID, status=DisputeStatus.UNDER_REVIEW)
    execute = MagicMock()
    with (
        patch(S + "load_dispute_snapshot", return_value=snapshot),
        patch(S + "resolve_transition", return_value=object()),
        patch(S + "ensure_refund_allowed") as ensure,
        patch(S + "execute_refund", execute),
        patch(S + "evaluate_and_release", return_value=_RELEASED),
        patch(S + "_refuse_refund_after_release"),
        patch(S + "assert_refund_not_by_hand"),
        patch(S + "transition_dispute"),
        patch(S + "_load_dispute_row", return_value=MagicMock()),
    ):
        resolve(
            MagicMock(),
            dispute_id=DISPUTE_ID,
            admin_user_id="66666666-6666-6666-6666-666666666666",
            decision="resolved_release",
            admin_decision="decided",
            refund_idempotency_key="dispute-redrive-0002",
        )
    execute.assert_not_called()
    ensure.assert_not_called()


@pytest.mark.parametrize("bad", ["short", "has space in it", "a" * 65, "bad{key}-0001"])
def test_request_models_reject_malformed_key(bad: str) -> None:
    from app.routers.admin_disputes import DecideDisputeRequest
    from app.routers.disputes import ResolveRequest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ResolveRequest(decision="resolved_refund", admin_decision="x", refund_idempotency_key=bad)
    with pytest.raises(ValidationError):
        DecideDisputeRequest(decision="full_refund", note="x", refund_idempotency_key=bad)
