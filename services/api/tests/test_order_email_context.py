"""Rich order email context: discount maths, links, address privacy, failure fallback."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.notifications.adapters.email import render_email_html, render_email_plain_text
from app.services.orders.email_context import (
    build_order_email_context,
    discount_percent,
    order_links,
)


@pytest.mark.parametrize(
    ("price", "compare_at", "expected"),
    [
        (8000, 10000, 20),
        (9999, 10000, None),  # 0% gap
        (9600, 10000, None),  # 4% gap is under the 5% floor
        (9500, 10000, 5),
        (10000, 10000, None),  # equal: not a discount
        (12000, 10000, None),  # bad data: compare-at below price
        (5000, None, None),
        (None, 10000, None),
        (0, 10000, None),
        (True, 10000, None),
        (1, 3, 66),  # rounds down, never up
        (10**12, 2 * 10**12, 50),
    ],
)
def test_discount_percent(price: Any, compare_at: Any, expected: int | None) -> None:
    assert discount_percent(price, compare_at) == expected


class _Resp:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, *_a: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._rows = [r for r in self._rows if str(r.get(column)) == str(value)]
        return self

    def order(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def limit(self, n: int) -> _Query:
        self._rows = self._rows[:n]
        return self

    def execute(self) -> _Resp:
        return _Resp(self._rows)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self.tables = tables

    def table(self, name: str) -> _Query:
        return _Query(list(self.tables.get(name, [])))


def _client(*, compare_at: int | None, pickup: bool = False) -> _Client:
    return _Client(
        {
            "orders": [
                {
                    "id": "o1",
                    "fulfilment": "pickup" if pickup else "delivery",
                    "address_id": "a1",
                }
            ],
            "addresses": [
                {"id": "a1", "landmark": "Near Shoprite, Kabulonga", "phone": "+260971111111"}
            ],
            "order_items": [
                {
                    "id": "i1",
                    "order_id": "o1",
                    "qty": 2,
                    "unit_price_ngwee": 8000,
                    "title_snapshot": "Kettle",
                    "item_kind": "product",
                },
                {
                    "id": "i2",
                    "order_id": "o1",
                    "qty": 1,
                    "unit_price_ngwee": 500,
                    "title_snapshot": "Ticket",
                    "item_kind": "ticket",
                },
            ],
            "order_item_products": [{"order_item_id": "i1", "listing_id": "l1"}],
            "vendor_listings": [{"id": "l1", "compare_at_ngwee": compare_at, "product_id": "p1"}],
            "products": [{"id": "p1", "slug": "kettle-1l"}],
            "listing_images": [
                {"listing_id": "l1", "cloudinary_public_id": "x/kettle", "position": 1}
            ],
        }
    )


def test_context_has_items_address_and_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://vergeo5.com")
    ctx = build_order_email_context(_client(compare_at=10000), "o1")
    assert ctx["address_label"] == "Near Shoprite, Kabulonga"
    assert "260971111111" not in str(ctx)  # phone never travels in the email payload
    assert ctx["order_url"] == "https://vergeo5.com/en/account/orders/o1"
    assert len(ctx["items"]) == 1  # the ticket line is not a product row
    item = ctx["items"][0]
    assert item["discount_percent"] == 20
    assert item["item_url"] == "https://vergeo5.com/en/p/kettle-1l"
    assert item["qty"] == 2


def test_no_discount_without_real_compare_at() -> None:
    ctx = build_order_email_context(_client(compare_at=None), "o1")
    assert ctx["items"][0]["discount_percent"] is None
    assert ctx["items"][0]["compare_at_ngwee"] is None


def test_bad_compare_at_never_shows_discount() -> None:
    ctx = build_order_email_context(_client(compare_at=7000), "o1")
    assert ctx["items"][0]["discount_percent"] is None


def test_pickup_order_uses_pickup_label() -> None:
    ctx = build_order_email_context(_client(compare_at=None, pickup=True), "o1")
    assert ctx["address_label"] == "Pickup from the shop"
    assert ctx["fulfilment"] == "pickup"


def test_failure_returns_empty_context() -> None:
    class _Boom:
        def table(self, _name: str) -> Any:
            raise RuntimeError("db down")

    assert build_order_email_context(_Boom(), "o1") == {}


def test_order_links() -> None:
    assert order_links("abc")["track_url"].endswith("/en/account/orders/abc")


def test_orders_longer_than_the_list_say_how_many_more(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")
    client = _client(compare_at=None)
    client.tables["order_items"] = [
        {
            "id": f"i{n}",
            "order_id": "o1",
            "qty": 1,
            "unit_price_ngwee": 100,
            "title_snapshot": f"Thing {n}",
            "item_kind": "product",
        }
        for n in range(8)
    ]
    ctx = build_order_email_context(client, "o1")
    assert len(ctx["items"]) == 5 and ctx["item_count"] == 8
    _, html_body, _, _ = render_email_html("order_confirmed", payload=ctx)
    assert "and 3 more" in html_body
    assert "and 3 more" in render_email_plain_text("order_confirmed", payload=ctx)
