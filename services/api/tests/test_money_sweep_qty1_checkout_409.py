"""Checkout session: a lost claim becomes a clear 409 and leaves no hold behind.

Postgres-free. The claim seam is patched to model the losing buyer of a
quantity-1 listing (claim_reservation -> claimed=False, as the SQL authority
returns NULL). Proves the router half of the two-buyer story: the loser gets
409 ``checkout.stock_unavailable`` pointing back to the cart, the pending
session is abandoned, and holds taken for earlier lines are released.
"""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

from app.services.stock.claim import ClaimResult
from tests.test_checkout import VALID_TOKEN, VENDOR_A, _make_client, _mock_cart_tables

CART_ID = str(uuid.uuid4())


def _service() -> MagicMock:
    service = MagicMock()
    inserted: list[dict[str, Any]] = []
    service.inserted_groups = inserted

    def table(name: str) -> MagicMock:
        t = MagicMock()
        if name == "checkout_groups":

            def insert(payload: dict[str, Any]) -> MagicMock:
                inserted.append(payload)
                return MagicMock(execute=MagicMock(return_value=MagicMock(data=[payload])))

            t.insert.side_effect = insert
        elif name == "delivery_zones":
            t.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=[{"zone_key": "lusaka_a", "label": "Band A", "fee_ngwee": 3000}]
            )
        elif name == "platform_config":
            t.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
                MagicMock(data={"value": 20000})
            )
        elif name == "vendors":
            t.select.return_value.in_.return_value.execute.return_value = MagicMock(
                data=[{"id": VENDOR_A, "display_name": "Shop A"}]
            )
        elif name == "vendor_locations":
            t.select.return_value.in_.return_value.execute.return_value = MagicMock(data=[])
        elif name == "profiles":
            t.select.return_value.eq.return_value.maybe_single.return_value.execute.return_value = (
                MagicMock(data={"phone": "+260971000001"})
            )
        return t

    service.client.table.side_effect = table
    return service


def _post(claim: Any) -> tuple[Any, dict[str, MagicMock], MagicMock]:
    listing_id = str(uuid.uuid4())
    items = [
        {
            "id": str(uuid.uuid4()),
            "listing_id": listing_id,
            "qty": 1,
            "unit_price_ngwee": 10_000,
            "wholesale": False,
        }
    ]
    service = _service()
    mocks: dict[str, MagicMock] = {}
    listings = {
        listing_id: {
            "id": listing_id,
            "vendor_id": VENDOR_A,
            "title_override": "Phone",
            "price_ngwee": 10_000,
            "wholesale": False,
            "moq": 1,
            "price_tiers": None,
            "status": "active",
            "product_class": "A",
            "condition": "new",
            "fulfilment_mode": "stocked",
            "lead_time_days": None,
            "vendor_capacity_per_week": None,
            "defect_notes": None,
            "sale_unit": "each",
            "unit_step_milli": 1000,
            "min_steps": 1,
            "stock_mode": "tracked",
            "stock_qty": 1,
            "products": {"name": "Phone"},
        }
    }
    with (
        patch("app.routers.checkout.fetch_listings_for_items", return_value=listings),
        patch("app.routers.checkout.load_cart_ticket_lines", return_value=[]),
        patch("app.routers.checkout.get_user_client") as user_client,
        patch("app.routers.checkout.claim_reservation", side_effect=claim) as claim_mock,
        patch("app.routers.checkout._supersede_own_pending_sessions", return_value=0),
        patch("app.routers.checkout.get_reservation_ttl_minutes", return_value=15),
        patch("app.routers.checkout.expire_checkout_group_if_unpaid") as expire,
        patch("app.routers.checkout._release_session_holds", return_value=0) as release,
    ):
        user_client.return_value = _mock_cart_tables(CART_ID, items)
        client = _make_client(service)
        response = client.post(
            "/checkout/session", headers={"Authorization": f"Bearer {VALID_TOKEN}"}
        )
    mocks.update(claim=claim_mock, expire=expire, release=release)
    return response, mocks, service


def _lost(**kwargs: Any) -> ClaimResult:
    return ClaimResult(
        claimed=False,
        listing_id=str(kwargs["listing_id"]),
        checkout_group_id=str(kwargs["checkout_group_id"]),
        qty=int(kwargs["qty"]),
    )


def _won(**kwargs: Any) -> ClaimResult:
    return ClaimResult(
        claimed=True,
        listing_id=str(kwargs["listing_id"]),
        checkout_group_id=str(kwargs["checkout_group_id"]),
        qty=int(kwargs["qty"]),
        remaining_stock_qty=0,
    )


def test_losing_buyer_gets_clear_409_pointing_back_to_cart() -> None:
    response, mocks, _ = _post(_lost)
    assert response.status_code == 409, response.text
    body = response.json()
    assert "checkout.stock_unavailable" in response.text
    assert "cart" in response.text
    assert "listing_id" in str(body)


def test_losing_buyer_session_is_abandoned_and_holds_released() -> None:
    response, mocks, service = _post(_lost)
    assert response.status_code == 409
    session_id = service.inserted_groups[0]["id"]
    mocks["expire"].assert_called_once()
    assert mocks["expire"].call_args.kwargs["checkout_group_id"] == session_id
    assert mocks["expire"].call_args.kwargs["terminal_status"] == "abandoned"
    mocks["release"].assert_called_once_with(session_id)


def test_winning_buyer_is_not_blocked_and_nothing_is_released() -> None:
    response, mocks, _ = _post(_won)
    assert response.status_code == 200, response.text
    assert response.json()["reservations"][0]["claimed"] is True
    mocks["expire"].assert_not_called()
    mocks["release"].assert_not_called()
