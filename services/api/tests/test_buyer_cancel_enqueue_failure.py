"""#1241: a failed refund enqueue must not leave the ticket voided."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from app.services.events import buyer_cancellation as bc

ROW = {
    "ticket_id": "t",
    "status": "issued",
    "holder_user_id": "u",
    "order_item_id": "oi",
    "starts_at": (datetime.now(UTC) + timedelta(days=30)).isoformat(),
    "event_id": "e",
    "order_id": "o",
    "qty": 1,
    "unit_price_ngwee": 10_000,
    "customer_id": "c",
    "platform_fee_ngwee": 0,
    "is_free": False,
}
T = "11111111-1111-1111-1111-111111111111"


def test_enqueue_failure_restores_ticket_and_reraises() -> None:
    restored: list[str] = []

    def boom(**_: object) -> bool:
        raise RuntimeError("db down")

    with (
        patch.object(bc, "_load_holder_ticket_for_cancel", return_value=dict(ROW)),
        patch.object(bc, "_void_issued_ticket", return_value=True),
        patch.object(bc, "_restore_voided_ticket", side_effect=lambda t, h: restored.append(t)),
        patch.object(bc, "enqueue_event_refund_job", side_effect=boom),
        pytest.raises(RuntimeError),
    ):
        bc.cancel_buyer_ticket(ticket_id=T, holder_user_id="u")
    assert restored == [T]


def test_enqueue_success_does_not_restore() -> None:
    restored: list[str] = []
    with (
        patch.object(bc, "_load_holder_ticket_for_cancel", return_value=dict(ROW)),
        patch.object(bc, "_void_issued_ticket", return_value=True),
        patch.object(bc, "_restore_voided_ticket", side_effect=lambda t, h: restored.append(t)),
        patch.object(bc, "enqueue_event_refund_job", return_value=True),
    ):
        result = bc.cancel_buyer_ticket(ticket_id=T, holder_user_id="u")
    assert result.queued is True
    assert restored == []


def test_opt_out_enqueue_failure_restores_ticket() -> None:
    restored: list[str] = []

    def boom(**_: object) -> bool:
        raise RuntimeError("db down")

    with (
        patch.object(bc, "_load_holder_ticket_for_cancel", return_value=dict(ROW)),
        patch.object(bc, "_open_reschedule", return_value=("r", "2030-01-01")),
        patch.object(bc, "_void_issued_ticket", return_value=True),
        patch.object(bc, "_restore_voided_ticket", side_effect=lambda t, h: restored.append(t)),
        patch.object(bc, "enqueue_event_refund_job", side_effect=boom),
        pytest.raises(RuntimeError),
    ):
        bc.opt_out_rescheduled_ticket(ticket_id=T, holder_user_id="u")
    assert restored == [T]


def test_restore_sql_skips_ticket_with_existing_refund_job() -> None:
    captured: list[str] = []
    with patch.object(bc, "run_sql_script", side_effect=lambda q: captured.append(q)):
        bc._restore_voided_ticket(T, T)
    sql = captured[0]
    assert "NOT EXISTS" in sql and "event_refund_jobs" in sql
    assert f"'{T}'" in sql and "status = 'void'" in sql


def test_restore_failure_does_not_mask_original_error() -> None:
    def boom(**_: object) -> bool:
        raise RuntimeError("original")

    with (
        patch.object(bc, "_load_holder_ticket_for_cancel", return_value=dict(ROW)),
        patch.object(bc, "_void_issued_ticket", return_value=True),
        patch.object(bc, "_restore_voided_ticket", side_effect=ValueError("restore failed")),
        patch.object(bc, "enqueue_event_refund_job", side_effect=boom),
        pytest.raises(RuntimeError, match="original"),
    ):
        bc.cancel_buyer_ticket(ticket_id=T, holder_user_id="u")
