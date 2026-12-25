"""Cart lines carry a thumbnail id; the read never fails or changes money because of it."""

from __future__ import annotations

from typing import Any

import pytest
from app.routers import cart as cart_router
from app.services.cart import line_images

LISTING = "1633639e-0000-4000-8000-000000000001"
LISTING_2 = "1633639e-0000-4000-8000-000000000002"
VENDOR = "9e000000-0000-4000-8000-000000000001"


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def order(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def execute(self) -> _Resp:
        return _Resp(self._rows)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables

    def table(self, name: str) -> _Query:
        return _Query(self._tables.get(name, []))


def test_listing_photo_wins_then_product_photo(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _Client(
        {
            "listing_images": [
                {"listing_id": LISTING, "cloudinary_public_id": "b", "position": 2},
                {"listing_id": LISTING, "cloudinary_public_id": "a", "position": 0},
            ],
            "vendor_listings": [{"id": LISTING_2, "product_id": "p2"}],
            "product_images": [{"product_id": "p2", "cloudinary_public_id": "prod", "position": 0}],
        }
    )
    monkeypatch.setattr(line_images, "service_db_client", lambda: client)
    assert line_images.lookup_cart_line_images([LISTING, LISTING_2]) == {
        LISTING: "a",
        LISTING_2: "prod",
    }


def test_lookup_failure_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom() -> Any:
        raise RuntimeError("db down")

    monkeypatch.setattr(line_images, "service_db_client", boom)
    assert line_images.lookup_cart_line_images([LISTING]) == {}


def test_cart_response_adds_image_and_keeps_money(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cart_router, "_load_ticket_lines_for_read", lambda *_a, **_k: [])
    monkeypatch.setattr(cart_router, "_price_cart_offers", lambda views, _customer: (views, None))
    monkeypatch.setattr(cart_router, "lookup_cart_line_images", lambda _ids: {LISTING: "shop/a"})
    res = cart_router._build_cart_response(
        cart_id="cart",
        items=[
            {"id": "c1", "listing_id": LISTING, "qty": 2, "unit_price_ngwee": 1500},
            {"id": "c2", "listing_id": LISTING_2, "qty": 1, "unit_price_ngwee": 700},
        ],
        listings_by_id={
            LISTING: {"id": LISTING, "vendor_id": VENDOR, "title_override": "Tote"},
            LISTING_2: {"id": LISTING_2, "vendor_id": VENDOR, "title_override": "Cap"},
        },
    )
    by_listing = {line.listing_id: line for line in res.items}
    assert by_listing[LISTING].image_public_id == "shop/a"
    assert by_listing[LISTING_2].image_public_id is None
    assert res.subtotal_ngwee == 3700
    grouped = res.vendor_groups[0].items
    assert {line.listing_id: line.image_public_id for line in grouped}[LISTING] == "shop/a"
