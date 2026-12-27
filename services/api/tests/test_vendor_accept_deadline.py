"""Vendor acceptance deadline sweeper: cancel + refund paid orders nobody accepted.

Postgres-free: the DB helpers, the guarded transition and the refund starter are patched.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.services.orders.state import (
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    OrderStatus,
    _has_refund_authority,
    resolve_transition,
)
from fastapi.testclient import TestClient

TOKEN = "accept-deadline-token"
PATH = "/internal/order-jobs/expire-unaccepted"
HEADERS = {"X-Internal-Token": TOKEN}
ORDER_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
MOD = "app.routers.internal_order_jobs"
DEST = "app.services.refunds.destination.resolve_operator_refund_destination"
SINCE = datetime(2026, 12, 6, tzinfo=UTC)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("INTERNAL_ORDER_JOBS_TOKEN", TOKEN)
    from app.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _patches(*, flag: bool = True, payouts: bool = True) -> Any:
    return (
        patch("app.deps.get_supabase_client", side_effect=lambda: iter([MagicMock()])),
        patch("app.services.coupons.store.flag_enabled", return_value=flag),
        patch("app.services.payouts.gate.payouts_enabled", return_value=payouts),
        patch(f"{MOD}._vendor_accept_hours", return_value=24),
        patch(f"{MOD}._vendor_accept_since", return_value=SINCE),
        patch(DEST, return_value=("260971234567", "mtn")),
    )


def test_flag_off_does_nothing(client: TestClient) -> None:
    p1, p2, p3, p4, p5, p6 = _patches(flag=False)
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates") as listing,
        patch(f"{MOD}.transition_order") as transition,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["enabled"] is False
    listing.assert_not_called()
    transition.assert_not_called()


def test_payouts_off_does_nothing(client: TestClient) -> None:
    # Cancelling a paid order while payouts are off would strand the buyer's money.
    p1, p2, p3, p4, p5, p6 = _patches(payouts=False)
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates") as listing,
        patch(f"{MOD}.transition_order") as transition,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["enabled"] is False
    listing.assert_not_called()
    transition.assert_not_called()


def test_requires_internal_token(client: TestClient) -> None:
    assert client.post(PATH, json={}).status_code in {401, 403}


def test_expired_order_is_rejected_by_system_then_refunded(client: TestClient) -> None:
    p1, p2, p3, p4, p5, p6 = _patches()
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates", return_value=[ORDER_ID]),
        patch(f"{MOD}.transition_order") as transition,
        patch("app.routers.vendor_orders._start_vendor_reject_refund", return_value=True) as refund,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["enabled"] is True
    assert body["cancelled"] == 1
    assert body["refund_started"] == 1
    kwargs = transition.call_args.kwargs
    assert kwargs["event"] == OrderEvent.REJECT
    assert kwargs["actor_role"] == ActorRole.SYSTEM
    assert kwargs["actor_id"] == SYSTEM_ACTOR_ID
    assert kwargs["refund_path"] is True
    assert refund.call_args.kwargs["order_id"] == ORDER_ID


def test_vendor_acted_meanwhile_no_refund(client: TestClient) -> None:
    p1, p2, p3, p4, p5, p6 = _patches()
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates", return_value=[ORDER_ID]),
        patch(
            f"{MOD}.transition_order",
            side_effect=AppError(code="order_invalid_transition", message="x", http_status=409),
        ),
        patch("app.routers.vendor_orders._start_vendor_reject_refund") as refund,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["cancelled"] == 0
    assert body["skipped"] == 1
    refund.assert_not_called()


def test_candidate_sql_waits_for_payment_time_not_order_creation() -> None:
    from app.routers.internal_order_jobs import _list_unaccepted_paid_candidates

    with patch(f"{MOD}.run_sql_script") as run:
        run.return_value = MagicMock(ok=True, rows=[])
        _list_unaccepted_paid_candidates(
            limit=10, cursor=None, now=datetime(2026, 12, 7, tzinfo=UTC), hours=24, since=SINCE
        )
    script = run.call_args.args[0]
    assert "o.status = 'placed'" in script
    assert "o.cod = false" in script
    assert "p.status = 'success'" in script
    assert "max(p.updated_at)" in script
    assert "2026-12-06T00:00:00" in script
    # Floor: orders paid before the configured start are never touched.
    assert "BETWEEN" in script
    # Goods only: tickets and services stay placed after payment and are never touched.
    assert "oi.item_kind = 'product'" in script
    assert "oi.item_kind <> 'product'" in script


def test_system_may_reject_placed_order() -> None:
    resolved = resolve_transition(
        from_status=OrderStatus.PLACED,
        event=OrderEvent.REJECT,
        actor_role=ActorRole.SYSTEM,
        fulfilment="delivery",
    )
    assert resolved.permitted


def test_system_refund_authority_is_reject_only() -> None:
    assert _has_refund_authority(True, ActorRole.SYSTEM, OrderEvent.REJECT)
    # A system cancel of collected money, or a reject without the refund path, is refused.
    assert not _has_refund_authority(True, ActorRole.SYSTEM, OrderEvent.CANCEL)
    assert not _has_refund_authority(False, ActorRole.SYSTEM, OrderEvent.REJECT)
    assert not _has_refund_authority(True, ActorRole.CUSTOMER, OrderEvent.REJECT)
    assert _has_refund_authority(True, ActorRole.VENDOR, OrderEvent.REJECT)


def test_destination_failure_leaves_order_untouched_and_batch_continues(
    client: TestClient,
) -> None:
    other = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    p1, p2, p3, p4, p5, _ = _patches()
    dest = AppError(code="refund.destination_unverified", message="x", http_status=422)
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        patch(f"{MOD}._list_unaccepted_paid_candidates", return_value=[ORDER_ID, other]),
        patch(DEST, side_effect=[dest, ("260971234567", "mtn")]),
        patch(f"{MOD}.transition_order") as transition,
        patch("app.routers.vendor_orders._start_vendor_reject_refund", return_value=True) as refund,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    # The unverifiable order is NOT cancelled (it would never be retried); the next is.
    assert body["skipped"] == 1
    assert body["cancelled"] == 1
    assert transition.call_count == 1
    assert transition.call_args.kwargs["order_id"] == other
    assert refund.call_args.kwargs["order_id"] == other


def test_unexpected_error_on_one_order_does_not_kill_the_batch(client: TestClient) -> None:
    other = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    p1, p2, p3, p4, p5, p6 = _patches()
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates", return_value=[ORDER_ID, other]),
        patch(f"{MOD}.transition_order", side_effect=[ValueError("boom"), None]),
        patch("app.routers.vendor_orders._start_vendor_reject_refund", return_value=True),
    ):
        response = client.post(PATH, json={}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["cancelled"] == 1
    assert response.json()["skipped"] == 1


def test_refund_start_failure_after_cancel_is_counted_not_hidden(client: TestClient) -> None:
    p1, p2, p3, p4, p5, p6 = _patches()
    with (
        p1,
        p2,
        p3,
        p4,
        p5,
        p6,
        patch(f"{MOD}._list_unaccepted_paid_candidates", return_value=[ORDER_ID]),
        patch(f"{MOD}.transition_order"),
        patch(
            "app.routers.vendor_orders._start_vendor_reject_refund", return_value=False
        ) as refund,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["cancelled"] == 1
    assert body["refund_started"] == 0
    assert refund.call_args.kwargs["alert"] == "vendor_accept_refund_pending"


def test_job_stays_off_without_a_since_floor(client: TestClient) -> None:
    p1, p2, p3, p4, _, p6 = _patches()
    with (
        p1,
        p2,
        p3,
        p4,
        p6,
        patch(f"{MOD}._vendor_accept_since", return_value=None),
        patch(f"{MOD}._list_unaccepted_paid_candidates") as listing,
    ):
        body = client.post(PATH, json={}, headers=HEADERS).json()
    assert body["enabled"] is False
    listing.assert_not_called()


@pytest.mark.parametrize(("configured", "expected"), [(1, 24), (11, 24), (12, 12), (48, 48)])
def test_accept_hours_has_a_floor(configured: int, expected: int) -> None:
    from app.routers.internal_order_jobs import _vendor_accept_hours

    with patch(f"{MOD}._read_config_int", return_value=configured):
        assert _vendor_accept_hours() == expected
