"""Shared by the admin order lists: order totals, and finding an order by its short number."""

from __future__ import annotations

import re
from typing import Any

# The number people see on the site is the first eight characters of the order id.
_ORDER_NUMBER_RE = re.compile(r"^#?\s*([0-9a-fA-F]{8})$")
# The database API returns at most 1,000 rows per request.
_ITEMS_PAGE_SIZE = 1000
_MONEY_COLUMNS = ("delivery_fee_ngwee", "platform_fee_ngwee")


def _ngwee(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def load_order_totals(client: Any, order_rows: list[dict[str, Any]]) -> dict[str, int]:
    """What each buyer pays, in ngwee: items, plus fees, less any coupon.

    ``orders`` has no total column, so the rows must hold ``delivery_fee_ngwee``,
    ``platform_fee_ngwee`` and ``coupon_discount_ngwee``.
    """
    if not order_rows:
        return {}
    totals = {
        str(row["id"]): sum(_ngwee(row.get(column)) for column in _MONEY_COLUMNS)
        - _ngwee(row.get("coupon_discount_ngwee"))
        for row in order_rows
    }
    order_ids = sorted(totals)
    start = 0
    while True:
        response = (
            client.table("order_items")
            .select("order_id, qty, unit_price_ngwee")
            .in_("order_id", order_ids)
            .order("id")
            .range(start, start + _ITEMS_PAGE_SIZE - 1)
            .execute()
        )
        page = response.data or []
        for item in page:
            order_id = str(item.get("order_id"))
            if order_id in totals:
                totals[order_id] += _ngwee(item.get("qty")) * _ngwee(item.get("unit_price_ngwee"))
        if len(page) < _ITEMS_PAGE_SIZE:
            break
        start += _ITEMS_PAGE_SIZE
    return {order_id: max(0, total) for order_id, total in totals.items()}


def order_number_range(text: str) -> tuple[str, str] | None:
    """The first and last order id that a short order number can stand for, else None."""
    match = _ORDER_NUMBER_RE.match(text.strip())
    if match is None:
        return None
    start = match.group(1).lower()
    return f"{start}-0000-0000-0000-000000000000", f"{start}-ffff-ffff-ffff-ffffffffffff"


def find_orders_by_number(client: Any, text: str) -> list[dict[str, Any]]:
    """Orders whose short number is ``text``; empty when it is not an order number."""
    bounds = order_number_range(text)
    if bounds is None:
        return []
    response = (
        client.table("orders").select("*").gte("id", bounds[0]).lte("id", bounds[1]).limit(20)
    ).execute()
    return [row for row in response.data or [] if isinstance(row, dict)]
