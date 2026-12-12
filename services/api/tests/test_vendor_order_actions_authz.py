"""C-T4 (B2 gap A6): vendor B can read or act on NONE of vendor A's order.

The API uses the service-role client, so RLS does not protect these routes: the
handler's own ownership check is the only barrier. Each case seeds vendor A's PAID
placed order, calls as vendor B, and asserts 403, no transition, no write and no
refund started. ``test_vendor_a_*`` proves the same fixture lets the owner through,
so a 403 here is the ownership check and not a broken fixture.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from app.services.orders.state import OrderEvent, OrderStatus, TransitionOutcome
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

USER_A, USER_B = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
VENDOR_A, VENDOR_B = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
CUSTOMER = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORDER_A = "dddddddd-dddd-dddd-dddd-dddddddddddd"
GROUP = "ffffffff-ffff-ffff-ffff-ffffffffffff"

# (method, suffix, json body) for the detail read and every vendor order action.
ACTIONS: list[tuple[str, str, dict[str, str] | None]] = [
    ("GET", "", None),
    ("POST", "/confirm", None),
    ("POST", "/reject", {"reason": "Out of stock, sorry"}),
    ("POST", "/pack", None),
    ("POST", "/ship", {"tracking_note": "Sent with bus company"}),
    ("POST", "/ready-for-collection", None),
    ("POST", "/ready-for-pickup", None),
]
ACTION_IDS = [f"{m} {s or '(detail)'}" for m, s, _ in ACTIONS]


def _seed() -> RecordingClient:
    return RecordingClient(
        {
            "vendors": [
                {"id": VENDOR_A, "owner_user_id": USER_A, "status": "active"},
                {"id": VENDOR_B, "owner_user_id": USER_B, "status": "active"},
            ],
            "orders": [
                {
                    "id": ORDER_A,
                    "checkout_group_id": GROUP,
                    "vendor_id": VENDOR_A,
                    "customer_id": CUSTOMER,
                    "status": "placed",
                    "fulfilment": "pickup",
                    "cod": False,
                    "delivery_fee_ngwee": 0,
                    "created_at": "2026-07-10T00:00:00Z",
                }
            ],
            "payments": [{"id": "p1", "checkout_group_id": GROUP, "status": "success"}],
            "order_items": [],
            "order_events": [],
        }
    )


def _outcome(event: OrderEvent) -> TransitionOutcome:
    return TransitionOutcome(
        order_id=ORDER_A,
        from_status=OrderStatus.PLACED,
        to_status=OrderStatus.CONFIRMED,
        event=event,
        actor_id=USER_A,
        note="test",
    )


@pytest.mark.parametrize(("method", "suffix", "body"), ACTIONS, ids=ACTION_IDS)
def test_vendor_b_cannot_read_or_act_on_vendor_a_order(
    monkeypatch: pytest.MonkeyPatch, method: str, suffix: str, body: dict[str, str] | None
) -> None:
    fake = _seed()
    app = make_app(monkeypatch, fake, user_id=USER_B, roles=frozenset({"vendor"}))
    with (
        patch("app.routers.vendor_orders.transition_order") as transition,
        patch("app.routers.vendor_orders._start_vendor_reject_refund") as refund,
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        resp = client.request(method, f"/vendor/orders/{ORDER_A}{suffix}", headers=AUTH, json=body)
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"]["code"] == "forbidden"
    transition.assert_not_called()
    refund.assert_not_called()
    assert fake.writes == [], f"refused request wrote: {fake.writes}"
    # The refusal must not leak vendor A's customer or order data.
    assert CUSTOMER not in resp.text and GROUP not in resp.text


def test_vendor_b_detail_does_not_leak_customer_details(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    fake.tables["orders"][0]["customer_name"] = "Secret Customer"
    app = make_app(monkeypatch, fake, user_id=USER_B, roles=frozenset({"vendor"}))
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.get(f"/vendor/orders/{ORDER_A}", headers=AUTH)
    assert resp.status_code == 403
    assert "Secret Customer" not in resp.text


def test_user_without_vendor_profile_cannot_act_on_vendor_a_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _seed()
    app = make_app(
        monkeypatch,
        fake,
        user_id="99999999-9999-9999-9999-999999999999",
        roles=frozenset({"vendor"}),
    )
    with (
        patch("app.routers.vendor_orders.transition_order") as transition,
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        resp = client.post(f"/vendor/orders/{ORDER_A}/reject", headers=AUTH, json={"reason": "no"})
    assert resp.status_code == 403
    transition.assert_not_called()
    assert fake.writes == []


@pytest.mark.parametrize("suffix", ["/confirm", "/pack"])
def test_vendor_a_owner_is_let_through_so_the_403_above_is_the_ownership_check(
    monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    """Control: same fixture, owner calls -> not 403, transition IS attempted."""
    fake = _seed()
    app = make_app(monkeypatch, fake, user_id=USER_A, roles=frozenset({"vendor"}))
    event = OrderEvent.CONFIRM if suffix == "/confirm" else OrderEvent.START_PROCESSING
    with (
        patch(
            "app.routers.vendor_orders.transition_order", return_value=_outcome(event)
        ) as transition,
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        resp = client.post(f"/vendor/orders/{ORDER_A}{suffix}", headers=AUTH)
    assert resp.status_code != 403, resp.text
    transition.assert_called_once()


def test_vendor_b_cannot_read_vendor_a_delivery_view(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /vendor/orders/{id}/delivery (order_delivery.py) is owner-checked too."""
    fake = _seed()
    app = make_app(monkeypatch, fake, user_id=USER_B, roles=frozenset({"vendor"}))
    view: MagicMock
    with (
        patch(
            "app.routers.order_delivery.dispatch_service.order_owner_and_vendor",
            return_value=(CUSTOMER, VENDOR_A, USER_A),
        ),
        patch(
            "app.routers.order_delivery.dispatch_service.is_courier_dispatch_enabled",
            return_value=True,
        ),
        patch("app.routers.order_delivery.dispatch_service.party_dispatch_view") as view,
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        resp = client.get(f"/vendor/orders/{ORDER_A}/delivery", headers=AUTH)
    assert resp.status_code == 404
    view.assert_not_called()
