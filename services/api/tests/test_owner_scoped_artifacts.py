"""C-T3 (B2 gap A5): pickup QR, gift receipt and pay-at-door are owner-only.

Customer B must get 404 for customer A's order on each artifact, with no pickup
token minted, no gift data returned and no payment prompt started. Each refusal
test has a control where the owner succeeds on the same fixture, so a green 404
is the ownership check and not a broken fixture.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER, STRANGER = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
VENDOR, VENDOR_OWNER = (
    "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    "33333333-3333-3333-3333-333333333333",
)
ORDER = "dddddddd-dddd-dddd-dddd-dddddddddddd"
GROUP = "ffffffff-ffff-ffff-ffff-ffffffffffff"
GIFT_MESSAGE = "Happy birthday from A"


def _seed(*, gift: bool = False) -> RecordingClient:
    from app.services.pickup.tokens import derive_pin, hash_pin

    return RecordingClient(
        {
            "orders": [
                {
                    "id": ORDER,
                    "checkout_group_id": GROUP,
                    "vendor_id": VENDOR,
                    "customer_id": OWNER,
                    "status": "ready",
                    "fulfilment": "pickup",
                    "cod": False,
                    "delivery_fee_ngwee": 0,
                    "created_at": "2026-07-10T00:00:00Z",
                    "is_gift": gift,
                    "pickup_qr_secret": "qr-secret",
                    "pickup_pin_hash": hash_pin(
                        pin=derive_pin(order_id=ORDER, version=1), order_id=ORDER
                    ),
                    "pickup_token_version": 1,
                }
            ],
            "vendors": [{"id": VENDOR, "owner_user_id": VENDOR_OWNER, "business_name": "Shop A"}],
            "order_items": [],
            "gift_details": [
                {
                    "checkout_group_id": GROUP,
                    "buyer_id": OWNER,
                    "recipient_name": "Recipient A",
                    "message": GIFT_MESSAGE,
                }
            ],
        }
    )


def _client(monkeypatch: pytest.MonkeyPatch, fake: RecordingClient, user: str) -> TestClient:
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-signing-secret")
    app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
    return TestClient(app, raise_server_exceptions=False)


# --------------------------------------------------------------------------- pickup QR


def test_pickup_qr_other_customer_gets_404_and_no_token(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    with _client(monkeypatch, fake, STRANGER) as client:
        resp = client.get(f"/account/orders/{ORDER}/pickup-qr", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert "qr_token" not in resp.text and "pin" not in resp.json().get("error", {}).get(
        "message", ""
    )
    assert fake.writes == []


def test_pickup_qr_owner_gets_a_token_control(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed()
    with _client(monkeypatch, fake, OWNER) as client:
        resp = client.get(f"/account/orders/{ORDER}/pickup-qr", headers=AUTH)
    assert resp.status_code == 200, resp.text
    assert resp.json()["qr_token"]


def test_pickup_qr_unknown_order_is_404_not_500(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch, _seed(), OWNER) as client:
        resp = client.get(
            "/account/orders/00000000-0000-0000-0000-000000000000/pickup-qr", headers=AUTH
        )
    assert resp.status_code == 404


# --------------------------------------------------------------------------- gift receipt


def test_gift_receipt_other_customer_gets_404(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _seed(gift=True)
    with _client(monkeypatch, fake, STRANGER) as client:
        resp = client.get(f"/account/orders/{ORDER}/gift-receipt", headers=AUTH)
    assert resp.status_code == 404, resp.text
    assert GIFT_MESSAGE not in resp.text and "Recipient A" not in resp.text
    assert fake.writes == []


def test_gift_receipt_owner_gets_it_control(monkeypatch: pytest.MonkeyPatch) -> None:
    with _client(monkeypatch, _seed(gift=True), OWNER) as client:
        resp = client.get(f"/account/orders/{ORDER}/gift-receipt", headers=AUTH)
    assert resp.status_code == 200, resp.text
    assert resp.json()["message"] == GIFT_MESSAGE


# --------------------------------------------------------------------------- pay at door

_DELIVERY = "app.routers.order_delivery"
_DOOR_SVC = "app.services.payments.door"


class _Door:
    """Door-payment seams, with BOTH feature flags ON so a refusal can only be ownership."""

    def __init__(self, owner_row: tuple[str, str, str] | None) -> None:
        dispatch = MagicMock(id="dispatch-1")
        self._patches = [
            patch(f"{_DELIVERY}.dispatch_service.order_owner_and_vendor", return_value=owner_row),
            patch(f"{_DELIVERY}.dispatch_service.is_courier_dispatch_enabled", return_value=True),
            patch(f"{_DELIVERY}.door_payments.is_pay_at_door_enabled", return_value=True),
            patch(f"{_DELIVERY}.fetch_latest_dispatch_for_order", return_value=dispatch),
            patch(f"{_DELIVERY}.door_payments.door_status", return_value=_status()),
            patch(f"{_DELIVERY}.door_payments.request_door_payment", new_callable=AsyncMock),
            patch(f"{_DELIVERY}.door_payments.poll_door_payment", new_callable=AsyncMock),
        ]
        self.mocks: list[MagicMock] = []

    def __enter__(self) -> _Door:
        self.mocks = [p.start() for p in self._patches]
        self.request = self.mocks[5]
        self.poll = self.mocks[6]
        for mock in (self.request, self.poll):
            mock.return_value = _status()
        return self

    def __exit__(self, *_exc: object) -> None:
        for p in self._patches:
            p.stop()


def _status() -> Any:
    from app.services.payments.door import disabled_status

    return disabled_status(enabled=True, applies=True)


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [("GET", "", None), ("POST", "", {"phone": "0961234567"}), ("POST", "/poll", None)],
    ids=["status", "request-prompt", "poll"],
)
def test_door_payment_other_customer_gets_404_and_no_prompt(
    monkeypatch: pytest.MonkeyPatch, method: str, suffix: str, body: dict[str, str] | None
) -> None:
    fake = _seed()
    with _Door((OWNER, VENDOR, VENDOR_OWNER)) as door, _client(monkeypatch, fake, STRANGER) as c:
        resp = c.request(
            method, f"/account/orders/{ORDER}/door-payment{suffix}", headers=AUTH, json=body
        )
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"] == "not_found"
    door.request.assert_not_awaited()
    door.poll.assert_not_awaited()
    assert fake.writes == []


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [("GET", "", None), ("POST", "", {"phone": "0961234567"}), ("POST", "/poll", None)],
    ids=["status", "request-prompt", "poll"],
)
def test_door_payment_owner_is_served_control(
    monkeypatch: pytest.MonkeyPatch, method: str, suffix: str, body: dict[str, str] | None
) -> None:
    """Control: same fixture, owner calls -> 200 and the prompt/poll IS awaited."""
    with _Door((OWNER, VENDOR, VENDOR_OWNER)) as door, _client(monkeypatch, _seed(), OWNER) as c:
        resp = c.request(
            method, f"/account/orders/{ORDER}/door-payment{suffix}", headers=AUTH, json=body
        )
    assert resp.status_code == 200, resp.text
    if suffix == "":
        assert door.request.await_count == (1 if method == "POST" else 0)
    else:
        door.poll.assert_awaited_once()


def test_door_payment_unknown_order_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    with _Door(None) as door, _client(monkeypatch, _seed(), OWNER) as client:
        resp = client.post(
            f"/account/orders/{ORDER}/door-payment", headers=AUTH, json={"phone": "0961234567"}
        )
    assert resp.status_code == 404
    door.request.assert_not_awaited()
