"""Failure path: unavailable cart line blocks checkout, remove unblocks, authz on delete."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser
from app.errors import AppError
from app.routers.checkout import _rederive_line_prices
from tests.test_checkout import CUSTOMER_ID, VALID_TOKEN, VENDOR_A, _make_client, _mock_cart_tables


async def _as_customer(_request: object) -> CurrentUser:
    return CurrentUser(id=CUSTOMER_ID, roles=frozenset({"customer"}), token=VALID_TOKEN)


CART_ID = str(uuid.uuid4())


def _mutable_cart_client(cart_id: str, rows: list[dict[str, Any]]) -> MagicMock:
    mock_client = MagicMock()
    delete_filter: dict[str, str] = {}

    def table_side_effect(name: str) -> MagicMock:
        table = MagicMock()
        if name == "carts":
            chain = table.select.return_value.eq.return_value.eq.return_value.limit.return_value
            chain.execute.return_value = MagicMock(
                data=[{"id": cart_id, "user_id": CUSTOMER_ID, "status": "active"}]
            )
        elif name == "cart_items":
            table.select.return_value.eq.return_value.execute.return_value = MagicMock(
                data=list(rows)
            )
            delete_chain = MagicMock()

            def eq(field: str, value: str) -> MagicMock:
                delete_filter[field] = value
                return delete_chain

            def execute() -> MagicMock:
                listing_id = delete_filter.get("listing_id", "")
                removed = [row for row in rows if row["listing_id"] == listing_id]
                rows[:] = [row for row in rows if row["listing_id"] != listing_id]
                delete_filter.clear()
                return MagicMock(data=removed)

            delete_chain.eq.side_effect = eq
            delete_chain.execute.side_effect = execute
            table.delete.return_value = delete_chain
        return table

    mock_client.table.side_effect = table_side_effect
    return mock_client


def _listing(listing_id: str, *, stock_qty: int, status: str = "active") -> dict[str, Any]:
    return {
        "id": listing_id,
        "vendor_id": VENDOR_A,
        "title_override": "Widget",
        "price_ngwee": 10_000,
        "wholesale": False,
        "moq": 1,
        "price_tiers": None,
        "status": status,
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
        "stock_qty": stock_qty,
        "products": {"name": "Widget"},
    }


def test_checkout_rederive_409_carries_unavailable_listing_id() -> None:
    good_id = str(uuid.uuid4())
    bad_id = str(uuid.uuid4())
    items = [
        {
            "id": str(uuid.uuid4()),
            "listing_id": good_id,
            "qty": 1,
            "unit_price_ngwee": 10_000,
            "wholesale": False,
        },
        {
            "id": str(uuid.uuid4()),
            "listing_id": bad_id,
            "qty": 1,
            "unit_price_ngwee": 10_000,
            "wholesale": False,
        },
    ]
    listings = {
        good_id: _listing(good_id, stock_qty=5),
        bad_id: _listing(bad_id, stock_qty=5, status="inactive"),
    }
    service = MagicMock()

    with patch("app.routers.checkout.fetch_rfq_threads_for_items", return_value={}):
        with pytest.raises(AppError) as excinfo:
            _rederive_line_prices(
                items,
                listings,
                business_eligible=False,
                service=service,
                customer_id=CUSTOMER_ID,
            )

    err = excinfo.value
    assert err.code == "checkout.cart_changed"
    assert err.http_status == 409
    conflict_ids = [row["listing_id"] for row in err.details["conflicts"]]
    assert bad_id in conflict_ids
    assert good_id not in conflict_ids


def test_delete_removes_only_the_unavailable_line() -> None:
    good_id = str(uuid.uuid4())
    bad_id = str(uuid.uuid4())
    remaining = [
        {
            "id": str(uuid.uuid4()),
            "listing_id": good_id,
            "qty": 1,
            "unit_price_ngwee": 10_000,
            "wholesale": False,
        },
        {
            "id": str(uuid.uuid4()),
            "listing_id": bad_id,
            "qty": 1,
            "unit_price_ngwee": 10_000,
            "wholesale": False,
        },
    ]
    listings = {
        good_id: _listing(good_id, stock_qty=5),
        bad_id: _listing(bad_id, stock_qty=5, status="inactive"),
    }

    cart_client = _mutable_cart_client(CART_ID, remaining)
    service = MagicMock()
    with (
        patch("app.routers.cart._optional_current_user", _as_customer),
        patch("app.routers.cart.fetch_listings_for_items", return_value=listings),
        patch("app.routers.cart.get_user_client", return_value=cart_client),
        patch("app.routers.checkout.fetch_rfq_threads_for_items", return_value={}),
    ):
        client = _make_client(service)
        removed = client.delete(
            f"/cart/items/{bad_id}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert removed.status_code == 200, removed.text
        payload = removed.json()
        assert len(payload["items"]) == 1
        assert payload["items"][0]["listing_id"] == good_id

        good_items = [
            {
                "id": str(uuid.uuid4()),
                "listing_id": good_id,
                "qty": 1,
                "unit_price_ngwee": 10_000,
                "wholesale": False,
            }
        ]
        _rederive_line_prices(
            good_items,
            listings,
            business_eligible=False,
            service=service,
            customer_id=CUSTOMER_ID,
        )


def test_delete_missing_line_is_not_found_for_this_cart() -> None:
    foreign_listing = str(uuid.uuid4())
    with (
        patch("app.routers.cart._optional_current_user", _as_customer),
        patch("app.routers.cart.fetch_listings_for_items", return_value={}),
        patch(
            "app.routers.cart.get_user_client",
            return_value=_mock_cart_tables(CART_ID, []),
        ),
    ):
        client = _make_client(MagicMock())
        response = client.delete(
            f"/cart/items/{foreign_listing}",
            headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "cart.item_not_found"
