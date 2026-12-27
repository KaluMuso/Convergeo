"""What was ordered, for the "new order" message to a shop.

A cash order queues that message with its product and quantity. A paid order queues it inside the
payment's own transaction with the order id only, so the rest is read just before sending.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.order_item_titles import display_title, resolve_missing_titles

logger = logging.getLogger(__name__)

NEW_ORDER_TEMPLATE = "vendor_new_order"


def fill_new_order(client: Any, template: str | None, payload: dict[str, Any]) -> None:
    """Add the short order number, product and quantity when they are missing.

    Never raises: a message without them is still better than none.
    """
    order_id = payload.get("order_id")
    if template != NEW_ORDER_TEMPLATE or not isinstance(order_id, str):
        return
    if payload.get("order_reference") in (None, order_id):
        payload["order_reference"] = order_id.replace("-", "")[:8].upper()
    if payload.get("product_title") and payload.get("quantity"):
        return
    try:
        response = (
            client.table("order_items")
            .select("id, qty, title_snapshot, is_offer_gift")
            .eq("order_id", order_id)
            .execute()
        )
        items = [row for row in response.data or [] if isinstance(row, dict)]
        if not items:
            return
        # Name what was bought, not the free gift that came with it.
        items.sort(key=lambda row: (bool(row.get("is_offer_gift")), str(row["id"])))
        titles = resolve_missing_titles(client, items)
        title = display_title(items[0], titles) or payload["order_reference"]
        more = len(items) - 1
        payload["product_title"] = f"{title} +{more}" if more else title
        payload["quantity"] = sum(int(row["qty"]) for row in items)
    except Exception as exc:
        logger.warning("orders.new_order_details_missing error_type=%s", type(exc).__name__)
