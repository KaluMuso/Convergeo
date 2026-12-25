"""A change-of-mind return closes when its refund has reached the buyer."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.services.refunds import state as refund_state
from app.services.refunds.state import (
    complete_refund_from_provider_payout,
    fail_refund_from_provider_payout,
)
from tests.test_refund_provider_authority import FakeService, FakeTable

PAYOUT = "33333333-0000-4000-8000-000000000001"


def _service(
    *,
    key: str,
    return_id: str,
    lane: int = 2,
    return_status: str = "requested",
    refund_status: str = "awaiting_payout",
) -> tuple[FakeService, dict[str, Any]]:
    service = FakeService()
    row = {"id": return_id, "lane": lane, "status": return_status}
    other = {"id": str(uuid.uuid4()), "lane": 2, "status": "requested"}
    table = FakeTable()
    table.rows = [row, other]
    service.client.tables["returns"] = table
    service.client.tables["refunds"].rows.append(
        {
            "id": str(uuid.uuid4()),
            "order_id": str(uuid.uuid4()),
            "status": refund_status,
            "payout_ref": PAYOUT,
            "breakdown": {},
            "source_key": key,
        }
    )
    return service, row


def _others_untouched(service: FakeService) -> bool:
    return bool(service.client.tables["returns"].rows[1]["status"] == "requested")


def test_it_closes_when_the_money_arrives() -> None:
    return_id = str(uuid.uuid4())
    service, row = _service(key=f"return-{return_id}", return_id=return_id)
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == "completed"
    assert _others_untouched(service)


def test_a_repeat_closes_a_return_the_first_call_missed() -> None:
    return_id = str(uuid.uuid4())
    service, row = _service(
        key=f"return-{return_id}", return_id=return_id, refund_status="completed"
    )
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == "completed"
    # Nothing is written to the refund's audit trail a second time.
    assert service.client.tables["audit_log"].rows == []


@pytest.mark.parametrize("refund_status", ["pending", "processing", "manual_review", "failed"])
def test_it_stays_open_until_the_money_arrives(refund_status: str) -> None:
    return_id = str(uuid.uuid4())
    service, row = _service(
        key=f"return-{return_id}", return_id=return_id, refund_status=refund_status
    )
    done = complete_refund_from_provider_payout(service, payout_id=PAYOUT)
    refund = service.client.tables["refunds"].rows[0]
    assert done is (refund["status"] == "completed")
    assert row["status"] == ("completed" if done else "requested")


def test_a_failed_refund_leaves_it_open(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(refund_state, "reverse_refund_ledger", lambda **_k: ["rev-1"])
    return_id = str(uuid.uuid4())
    service, row = _service(key=f"return-{return_id}", return_id=return_id)
    assert fail_refund_from_provider_payout(service, payout_id=PAYOUT, reason="failed") is True
    assert row["status"] == "requested"


def test_a_faulty_item_return_is_left_to_the_shops_acceptance() -> None:
    # Closing it here would skip the charge for the return trip.
    return_id = str(uuid.uuid4())
    service, row = _service(
        key=f"return-{return_id}-refund", return_id=return_id, lane=1, return_status="approved"
    )
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == "approved"


@pytest.mark.parametrize(
    ("lane", "status"), [(1, "requested"), (2, "rejected"), (2, "awaiting_hand_refund")]
)
def test_only_an_open_change_of_mind_return_closes(lane: int, status: str) -> None:
    return_id = str(uuid.uuid4())
    service, row = _service(
        key=f"return-{return_id}", return_id=return_id, lane=lane, return_status=status
    )
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == status


@pytest.mark.parametrize("key", ["", "return-", "return-not-an-id", "refund-order-x"])
def test_other_refunds_never_touch_returns(key: str) -> None:
    service, row = _service(key=key, return_id=str(uuid.uuid4()))
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == "requested"


def test_a_return_that_cannot_be_closed_never_disturbs_the_refund() -> None:
    return_id = str(uuid.uuid4())
    service, row = _service(key=f"return-{return_id}", return_id=return_id)
    returns = service.client.tables.pop("returns")
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert service.client.tables["refunds"].rows[0]["status"] == "completed"
    assert len(service.client.tables["audit_log"].rows) == 1
    service.client.tables["returns"] = returns
    assert complete_refund_from_provider_payout(service, payout_id=PAYOUT) is True
    assert row["status"] == "completed"
