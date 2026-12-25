"""Display facts for rich order emails: items with photo, address label and links.

Everything here is best-effort and read-only: a failure returns an empty context and
the email falls back to the plain text layout. Money stays integer ngwee; the discount
percentage comes only from a real ``compare_at_ngwee`` above the price paid.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.site_url import public_site_url
from app.services.categories.taxonomy import cloudinary_image_url

logger = logging.getLogger(__name__)

MAX_EMAIL_ITEMS = 5
_MAX_COUNTED_ITEMS = 100
MIN_DISCOUNT_PERCENT = 5


def discount_percent(price_ngwee: int | None, compare_at_ngwee: int | None) -> int | None:
    """Whole-percent discount from a real compare-at price, else ``None``.

    Integer maths, rounded down. ``None`` for missing/invalid data (compare-at not above
    price) and for gaps under ``MIN_DISCOUNT_PERCENT``. Never invents a "was" price.
    """
    if (
        not isinstance(price_ngwee, int)
        or not isinstance(compare_at_ngwee, int)
        or isinstance(price_ngwee, bool)
        or isinstance(compare_at_ngwee, bool)
        or price_ngwee <= 0
        or compare_at_ngwee <= price_ngwee
    ):
        return None
    percent = (compare_at_ngwee - price_ngwee) * 100 // compare_at_ngwee
    return percent if percent >= MIN_DISCOUNT_PERCENT else None


def _site() -> str:
    return public_site_url()


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def order_links(order_id: str) -> dict[str, str]:
    base = f"{_site()}/en/account/orders/{order_id}"
    return {"order_url": base, "track_url": base}


def _address_label(client: Any, order: dict[str, Any]) -> str:
    """Landmark text only: never phone number or GPS coordinates."""
    if order.get("fulfilment") == "pickup":
        return "Pickup from the shop"
    address_id = order.get("address_id")
    if not address_id:
        return ""
    rows = _rows(
        client.table("addresses").select("landmark").eq("id", str(address_id)).limit(1).execute()
    )
    return str(rows[0].get("landmark") or "").strip()[:160] if rows else ""


def _build_items(client: Any, order_id: str) -> tuple[list[dict[str, Any]], int]:
    """The first ``MAX_EMAIL_ITEMS`` product lines, and how many product lines there are."""
    items = _rows(
        client.table("order_items")
        .select("id, qty, unit_price_ngwee, title_snapshot, item_kind")
        .eq("order_id", order_id)
        .limit(_MAX_COUNTED_ITEMS)
        .execute()
    )
    out: list[dict[str, Any]] = []
    for item in items:
        if item.get("item_kind") != "product" or len(out) >= MAX_EMAIL_ITEMS:
            continue
        link = _rows(
            client.table("order_item_products")
            .select("listing_id")
            .eq("order_item_id", str(item["id"]))
            .limit(1)
            .execute()
        )
        listing_id = str(link[0]["listing_id"]) if link else ""
        compare_at: int | None = None
        image_url: str | None = None
        item_url = ""
        if listing_id:
            listing = _rows(
                client.table("vendor_listings")
                .select("compare_at_ngwee, product_id")
                .eq("id", listing_id)
                .limit(1)
                .execute()
            )
            if listing:
                value = listing[0].get("compare_at_ngwee")
                compare_at = value if isinstance(value, int) else None
                product_id = listing[0].get("product_id")
                if product_id:
                    product = _rows(
                        client.table("products")
                        .select("slug")
                        .eq("id", str(product_id))
                        .limit(1)
                        .execute()
                    )
                    if product and product[0].get("slug"):
                        item_url = f"{_site()}/en/p/{product[0]['slug']}"
            images = _rows(
                client.table("listing_images")
                .select("cloudinary_public_id, position")
                .eq("listing_id", listing_id)
                .order("position")
                .limit(1)
                .execute()
            )
            if images:
                image_url = cloudinary_image_url(str(images[0].get("cloudinary_public_id") or ""))
        price = item.get("unit_price_ngwee")
        out.append(
            {
                "title": str(item.get("title_snapshot") or "Item")[:120],
                "qty": int(item.get("qty") or 1),
                "unit_price_ngwee": price if isinstance(price, int) else 0,
                # Live listing value: orders do not snapshot compare-at yet.
                "compare_at_ngwee": compare_at,
                "discount_percent": discount_percent(
                    price if isinstance(price, int) else None, compare_at
                ),
                "image_url": image_url,
                "item_url": item_url,
            }
        )
    return out, sum(1 for item in items if item.get("item_kind") == "product")


def build_order_email_context(client: Any, order_id: str) -> dict[str, Any]:
    """Payload extras for customer order emails; ``{}`` on any failure."""
    try:
        context: dict[str, Any] = dict(order_links(order_id))
        orders = _rows(
            client.table("orders")
            .select("fulfilment, address_id")
            .eq("id", order_id)
            .limit(1)
            .execute()
        )
        if orders:
            context["fulfilment"] = str(orders[0].get("fulfilment") or "")
            context["address_label"] = _address_label(client, orders[0])
        context["items"], context["item_count"] = _build_items(client, order_id)
        return context
    except Exception:
        logger.warning("order email context failed for %s", order_id, exc_info=True)
        return {}
