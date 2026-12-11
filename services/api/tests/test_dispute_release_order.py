"""Admin "Release to vendor" must not be held by the dispute it is resolving (Duet #3).

Postgres-free: the escrow engine and the dispute store are patched.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.disputes.service import resolve
from app.services.disputes.state import DisputeStatus
from app.services.escrow import release_accounting
from app.services.escrow.release import ReleaseResult

S = "app.services.disputes.service."
DISPUTE_ID = "11111111-1111-1111-1111-111111111111"
ORDER_ID = "22222222-2222-2222-2222-222222222222"


def _run(release_result: ReleaseResult, decision: str = "resolved_release") -> Any:
    snapshot = SimpleNamespace(status=DisputeStatus.UNDER_REVIEW, order_id=ORDER_ID)
    release = MagicMock(return_value=release_result)
    transition = MagicMock()
    with (
        patch(S + "load_dispute_snapshot", return_value=snapshot),
        patch(S + "resolve_transition", return_value=object()),
        patch(S + "evaluate_and_release", release),
        patch(S + "transition_dispute", transition),
        patch(S + "_load_dispute_row", return_value=MagicMock()),
        patch(S + "_refuse_refund_after_release"),
    ):
        resolve(
            MagicMock(),
            dispute_id=DISPUTE_ID,
            admin_user_id="66666666-6666-6666-6666-666666666666",
            decision=decision,  # type: ignore[arg-type]
            admin_decision="decided",
        )
    return release, transition


def test_release_tells_engine_which_dispute_is_being_resolved() -> None:
    release, transition = _run(
        ReleaseResult(order_id=ORDER_ID, outcome="released", reason="buyer_confirm_received")
    )
    assert release.call_args.kwargs["resolving_dispute_id"] == DISPUTE_ID
    transition.assert_called_once()


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        ("held", "dispute_open"),
        ("not_eligible", "timers_not_met"),
        ("held", "ledger_lookup_failed"),
    ],
)
def test_release_not_posted_keeps_dispute_under_review(outcome: str, reason: str) -> None:
    with pytest.raises(AppError) as exc:
        _run(ReleaseResult(order_id=ORDER_ID, outcome=outcome, reason=reason))  # type: ignore[arg-type]
    assert exc.value.code == "dispute_release_not_posted"
    assert exc.value.http_status == 409


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [("already_released", "release_already_posted"), ("not_eligible", "cod_order")],
)
def test_nothing_to_release_still_resolves(outcome: str, reason: str) -> None:
    _, transition = _run(ReleaseResult(order_id=ORDER_ID, outcome=outcome, reason=reason))  # type: ignore[arg-type]
    transition.assert_called_once()


def _capture_sql(**kwargs: str) -> str:
    seen: list[str] = []

    def fake_sql(script: str) -> SimpleNamespace:
        seen.append(script)
        return SimpleNamespace(ok=True, rows=["0"])

    with patch.object(release_accounting, "run_sql_script", fake_sql):
        release_accounting.order_has_open_dispute(ORDER_ID, **kwargs)
    return seen[0]


def test_open_dispute_check_excludes_only_the_resolving_dispute() -> None:
    assert f"id <> '{DISPUTE_ID}'" in _capture_sql(excluding_dispute_id=DISPUTE_ID)
    assert "id <>" not in _capture_sql()
