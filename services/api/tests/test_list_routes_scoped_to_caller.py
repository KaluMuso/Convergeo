"""Ownership tests for the customer list routes, which have no id in the path.

The cross-owner matrix and the address/order tests cover routes that take an id. The list
routes (``GET /account/orders``, ``GET /account/addresses``) take none, so the only thing
keeping one customer from reading another's rows is the query filter on the caller.

Each test puts a row of another customer next to the caller's own row in the fake database.
The caller must get their own row back and nothing of the other customer's. A control test
as the owner proves the fake serves the data, so the refusals are not passing vacuously.
Removing the caller filter from either handler makes the stranger tests fail.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests.helpers.authz_fakes import AUTH, RecordingClient, make_app

OWNER = "11111111-1111-1111-1111-111111111111"
STRANGER = "22222222-2222-2222-2222-222222222222"
VENDOR = "33333333-3333-3333-3333-333333333333"
OWNER_ORDER = "aaaaaaaa-0000-0000-0000-00000000000a"
STRANGER_ORDER = "bbbbbbbb-0000-0000-0000-00000000000b"
OWNER_ADDRESS = "cccccccc-0000-0000-0000-00000000000c"
STRANGER_ADDRESS = "dddddddd-0000-0000-0000-00000000000d"
OWNER_LANDMARK = "Behind the owner's blue gate"
STRANGER_LANDMARK = "Behind the stranger's red gate"


def _order(order_id: str, customer_id: str, group: str) -> dict[str, Any]:
    return {
        "id": order_id,
        "checkout_group_id": group,
        "vendor_id": VENDOR,
        "customer_id": customer_id,
        "status": "confirmed",
        "fulfilment": "pickup",
        "cod": False,
        "delivery_fee_ngwee": 0,
        "created_at": "2026-12-01T10:00:00Z",
        "coupon_discount_ngwee": 0,
        "is_gift": False,
    }


def _address(address_id: str, user_id: str, landmark: str) -> dict[str, Any]:
    return {
        "id": address_id,
        "user_id": user_id,
        "label": "Home",
        "landmark": landmark,
        "lat": None,
        "lng": None,
        "phone": None,
        "area_slug": None,
        "address_type": "home",
        "created_at": "2026-12-01T10:00:00Z",
    }


def _seed() -> RecordingClient:
    return RecordingClient(
        {
            "orders": [
                _order(OWNER_ORDER, OWNER, "eeeeeeee-0000-0000-0000-00000000000e"),
                _order(STRANGER_ORDER, STRANGER, "ffffffff-0000-0000-0000-00000000000f"),
            ],
            "addresses": [
                _address(OWNER_ADDRESS, OWNER, OWNER_LANDMARK),
                _address(STRANGER_ADDRESS, STRANGER, STRANGER_LANDMARK),
            ],
            "vendors": [{"id": VENDOR, "name": "Kamwala Trading"}],
        }
    )


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Any:
    def build(user: str) -> TestClient:
        fake = _seed()
        app = make_app(monkeypatch, fake, user_id=user, roles=frozenset({"customer"}))
        monkeypatch.setattr("app.routers.account.get_user_client", lambda token: fake)
        return TestClient(app, raise_server_exceptions=False)

    return build


def _order_ids(payload: dict[str, Any]) -> set[str]:
    return {order["id"] for group in payload["groups"] for order in group["orders"]}


def test_owner_sees_their_own_orders_and_addresses(harness: Any) -> None:
    """Control: the fake serves both lists, so the stranger tests below are not vacuous."""
    with harness(OWNER) as client:
        orders = client.get("/account/orders", headers=AUTH)
        addresses = client.get("/account/addresses", headers=AUTH)
    assert orders.status_code == 200, orders.text
    assert _order_ids(orders.json()) == {OWNER_ORDER}
    assert addresses.status_code == 200, addresses.text
    assert [row["id"] for row in addresses.json()] == [OWNER_ADDRESS]


def test_order_list_never_includes_another_customers_orders(harness: Any) -> None:
    with harness(STRANGER) as client:
        response = client.get("/account/orders", headers=AUTH)
    assert response.status_code == 200, response.text
    assert _order_ids(response.json()) == {STRANGER_ORDER}
    assert OWNER_ORDER not in response.text


def test_address_list_never_includes_another_customers_addresses(harness: Any) -> None:
    with harness(STRANGER) as client:
        response = client.get("/account/addresses", headers=AUTH)
    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()] == [STRANGER_ADDRESS]
    assert OWNER_LANDMARK not in response.text


def test_a_customer_with_no_rows_gets_empty_lists(
    harness: Any,
) -> None:
    with harness("44444444-4444-4444-4444-444444444444") as client:
        orders = client.get("/account/orders", headers=AUTH)
        addresses = client.get("/account/addresses", headers=AUTH)
    assert orders.status_code == 200 and orders.json() == {"groups": []}
    assert addresses.status_code == 200 and addresses.json() == []
