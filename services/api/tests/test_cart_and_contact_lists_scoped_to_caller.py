"""#1368: the cart and the contact requests list are scoped to the caller.

Another person's rows sit beside the caller's in the fake database. The fake applies no
row-level security, so what keeps them apart here is each handler's own filter: removing
it makes a test below fail. The SQL function behind the contact requests list is checked
on a real Postgres in ``tests/rls/test_contact_requests_scope.py``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.routers.cart import GUEST_CART_COOKIE, _sign_guest_cart_cookie
from app.settings import get_settings
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER = "11111111-1111-1111-1111-111111111111"
STRANGER = "22222222-2222-2222-2222-222222222222"
GUEST_A = "guest-token-a"
GUEST_B = "guest-token-b"
VENDOR = "33333333-3333-3333-3333-333333333333"
STAMP = "2026-12-01T10:00:00Z"

CARTS = {
    "cart-owner": {"user_id": OWNER, "guest_token": None},
    "cart-stranger": {"user_id": STRANGER, "guest_token": None},
    "cart-guest-a": {"user_id": None, "guest_token": GUEST_A},
    "cart-guest-b": {"user_id": None, "guest_token": GUEST_B},
}


class _RequestsClient(RecordingClient):
    """Answers the contact requests function with one row and records what it was asked."""

    def __init__(self, row: dict[str, Any]) -> None:
        super().__init__()
        self._row = row

    def rpc(self, name: str, params: Any = None) -> Any:
        query = super().rpc(name, params)
        if name != "my_contact_requests":
            return query
        self.writes.append(("rpc", name, params))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=[self._row]))


def _seed() -> RecordingClient:
    return RecordingClient(
        {
            "carts": [{"id": cart, "status": "active", **row} for cart, row in CARTS.items()],
            "cart_items": [
                {
                    "id": f"item-of-{cart}",
                    "cart_id": cart,
                    "listing_id": "listing-1",
                    "qty": 1,
                    "unit_price_ngwee": 5_000,
                    "wholesale": False,
                }
                for cart in CARTS
            ],
            "vendor_listings": [
                {
                    "id": "listing-1",
                    "vendor_id": VENDOR,
                    "title_override": "Maize meal",
                    "price_ngwee": 5_000,
                    "wholesale": False,
                    "moq": 1,
                    "price_tiers": None,
                    "status": "active",
                    "product_class": "A",
                    "stock_mode": "tracked",
                    "stock_qty": 10,
                }
            ],
            "vendors": [{"id": VENDOR, "display_name": "Shop", "status": "active"}],
        }
    )


@pytest.fixture
def cart_app(monkeypatch: pytest.MonkeyPatch) -> Any:
    def build(user: str = OWNER) -> tuple[TestClient, RecordingClient]:
        fake = _seed()
        app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
        monkeypatch.setattr("app.routers.cart.get_user_client", lambda *_a, **_k: fake)
        return TestClient(app, raise_server_exceptions=False), fake

    return build


def _item_ids(body: dict[str, Any]) -> list[str]:
    return [item["id"] for group in body["vendor_groups"] for item in group["items"]]


@pytest.mark.parametrize(("user", "cart"), [(OWNER, "cart-owner"), (STRANGER, "cart-stranger")])
def test_signed_in_customer_gets_only_their_own_cart(cart_app: Any, user: str, cart: str) -> None:
    client, fake = cart_app(user)
    response = client.get("/cart", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json()["cart_id"] == cart
    assert _item_ids(response.json()) == [f"item-of-{cart}"]
    assert fake.writes == []


@pytest.mark.parametrize(("token", "cart"), [(GUEST_A, "cart-guest-a"), (GUEST_B, "cart-guest-b")])
def test_guest_gets_only_the_cart_of_their_cookie(cart_app: Any, token: str, cart: str) -> None:
    client, fake = cart_app()
    client.cookies.set(GUEST_CART_COOKIE, _sign_guest_cart_cookie(token, get_settings()))
    response = client.get("/cart")
    assert response.status_code == 200, response.text
    assert response.json()["cart_id"] == cart
    assert _item_ids(response.json()) == [f"item-of-{cart}"]
    assert fake.writes == []


def test_unsigned_cart_cookie_is_refused(cart_app: Any) -> None:
    client, fake = cart_app()
    client.cookies.set(GUEST_CART_COOKIE, GUEST_A)
    response = client.get("/cart")
    assert response.status_code == 401, response.text
    assert "item-of-" not in response.text
    assert fake.writes == []


def test_visitor_without_a_cookie_gets_an_empty_cart(cart_app: Any) -> None:
    client, fake = cart_app()
    response = client.get("/cart")
    assert response.status_code == 200, response.text
    assert _item_ids(response.json()) == []
    assert fake.writes == []


@pytest.mark.parametrize("user", [OWNER, STRANGER])
def test_contact_requests_are_asked_for_the_caller(
    monkeypatch: pytest.MonkeyPatch, user: str
) -> None:
    """The handler has no filter of its own, so the actor it sends is the whole scope."""
    row = {
        "id": "req-1",
        "from_user": user,
        "to_user": VENDOR,
        "note": None,
        "status": "pending",
        "created_at": STAMP,
        "outgoing": True,
    }
    fake = _RequestsClient(row)
    app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
    monkeypatch.setattr("app.services.social.flag.social_contacts_enabled", lambda *_a: True)
    with TestClient(app, raise_server_exceptions=False) as client:
        other = STRANGER if user == OWNER else OWNER
        response = client.get(f"/contacts/requests?p_actor={other}", headers=AUTH)
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == ["req-1"]
    assert fake.writes_to("my_contact_requests") == [
        ("rpc", "my_contact_requests", {"p_actor": user})
    ]
