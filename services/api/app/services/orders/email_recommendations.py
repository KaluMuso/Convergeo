"""'You may also like' picks for order emails (transactional, not marketing).

Same vendor and category first, then the same category from other vendors. Only real,
in-stock, customer-visible listings with a genuine photo: active listing under an active
vendor and an active (approved) product, no demo/synthetic media, never something already
in the order. Fewer than ``MIN_PICKS`` valid picks means no block at all (never padded).
Bounded: a handful of indexed queries, each with a limit. Best-effort: any failure
returns ``[]``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from app.core.site_url import public_site_url
from app.services.catalog_visibility import active_vendor_ids
from app.services.categories.taxonomy import cloudinary_image_url
from app.services.listings.demo import fetch_demo_listing_ids, fetch_demo_only_vendor_ids
from app.services.orders.email_context import discount_percent

logger = logging.getLogger(__name__)

MAX_PICKS = 6
MIN_PICKS = 4
_CANDIDATES = 30


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _in_stock(row: dict[str, Any]) -> bool:
    if row.get("stock_mode") == "always_available":
        return True
    qty = row.get("stock_qty")
    return isinstance(qty, int) and qty > 0


def _listing_columns() -> str:
    return (
        "id, vendor_id, product_id, title_override, price_ngwee, compare_at_ngwee, "
        "stock_mode, stock_qty, wholesale, status"
    )


def related_picks(client: Any, order_id: str, *, template: str) -> list[dict[str, Any]]:
    """Up to ``MAX_PICKS`` display dicts, or ``[]`` when fewer than ``MIN_PICKS`` qualify."""
    try:
        return _related_picks(client, order_id, template=template)
    except Exception:
        logger.warning("related picks failed for order %s", order_id, exc_info=True)
        return []


def _related_picks(client: Any, order_id: str, *, template: str) -> list[dict[str, Any]]:
    orders = _rows(client.table("orders").select("vendor_id").eq("id", order_id).limit(1).execute())
    vendor_id = str(orders[0].get("vendor_id") or "") if orders else ""
    items = _rows(
        client.table("order_items").select("id").eq("order_id", order_id).limit(20).execute()
    )
    bought: set[str] = set()
    for item in items:
        for link in _rows(
            client.table("order_item_products")
            .select("listing_id")
            .eq("order_item_id", str(item["id"]))
            .limit(1)
            .execute()
        ):
            bought.add(str(link["listing_id"]))
    if not bought or not vendor_id:
        return []
    bought_listings = _rows(
        client.table("vendor_listings").select("id, product_id").in_("id", sorted(bought)).execute()
    )
    product_by_listing = {str(r["id"]): str(r.get("product_id") or "") for r in bought_listings}
    # The same product from another shop is still the thing they just bought.
    bought_products = {p for p in product_by_listing.values() if p}
    product_id = product_by_listing.get(sorted(bought)[0], "")
    category_id = ""
    if product_id:
        prod = _rows(
            client.table("products").select("category_id").eq("id", product_id).limit(1).execute()
        )
        category_id = str(prod[0].get("category_id") or "") if prod else ""

    candidates: list[dict[str, Any]] = []
    # Same vendor first, then same category from other vendors.
    candidates += _rows(
        client.table("vendor_listings")
        .select(_listing_columns())
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .limit(_CANDIDATES)
        .execute()
    )
    if category_id:
        cat_products = _rows(
            client.table("products")
            .select("id")
            .eq("category_id", category_id)
            .eq("status", "active")
            .limit(_CANDIDATES)
            .execute()
        )
        ids = [str(p["id"]) for p in cat_products]
        if ids:
            candidates += _rows(
                client.table("vendor_listings")
                .select(_listing_columns())
                .in_("product_id", ids)
                .eq("status", "active")
                .limit(_CANDIDATES)
                .execute()
            )
    seen: set[str] = set()
    pool: list[dict[str, Any]] = []
    for row in candidates:
        lid = str(row.get("id") or "")
        if (
            not lid
            or lid in seen
            or lid in bought
            or row.get("wholesale")
            or row.get("status") != "active"
            or not _in_stock(row)
            or not row.get("product_id")
            or str(row["product_id"]) in bought_products
            or not isinstance(row.get("price_ngwee"), int)
        ):
            continue
        seen.add(lid)
        pool.append(row)

    def rank(row: dict[str, Any], product: dict[str, Any]) -> int:
        same_vendor = str(row["vendor_id"]) == vendor_id
        same_cat = bool(category_id) and str(product.get("category_id")) == category_id
        # 0 = same vendor and category, 1 = same vendor, 2 = same category elsewhere
        return 0 if same_vendor and same_cat else 1 if same_vendor else 2

    picks = display_picks(client, pool, utm_medium="order", utm_campaign=template, rank=rank)
    return [pick for _id, pick in picks] if len(picks) >= MIN_PICKS else []


def display_picks(
    client: Any,
    pool: list[dict[str, Any]],
    *,
    utm_medium: str,
    utm_campaign: str,
    rank: Callable[[dict[str, Any], dict[str, Any]], int] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """``(listing id, display dict)`` for up to ``MAX_PICKS`` listings customers may see.

    ``pool`` rows are ``vendor_listings`` rows the caller already filtered for status, stock
    and wholesale. This drops hidden products, inactive or demo-only vendors, demo listings,
    items without a genuine photo and repeats of one product. Order is kept unless ``rank``.
    """
    if not pool:
        return []
    product_ids = sorted({str(r["product_id"]) for r in pool})
    products = {
        str(p["id"]): p
        for p in _rows(
            client.table("products")
            .select("id, name, slug, category_id, status")
            .in_("id", product_ids)
            .eq("status", "active")
            .execute()
        )
    }
    vendor_ids = sorted({str(r["vendor_id"]) for r in pool})
    ok_vendors = active_vendor_ids(client, vendor_ids) - fetch_demo_only_vendor_ids(
        client, vendor_ids
    )
    demo_listings = fetch_demo_listing_ids(client, [str(r["id"]) for r in pool])
    images = {
        str(r["listing_id"]): str(r.get("cloudinary_public_id") or "")
        for r in _rows(
            client.table("listing_images")
            .select("listing_id, cloudinary_public_id, position")
            .in_("listing_id", [str(r["id"]) for r in pool])
            .eq("position", 1)
            .execute()
        )
    }

    if rank is not None:
        pool = sorted(pool, key=lambda row: rank(row, products.get(str(row["product_id"]), {})))
    picks: list[tuple[str, dict[str, Any]]] = []
    picked_products: set[str] = set()
    for row in pool:
        product = products.get(str(row["product_id"]))
        public_id = images.get(str(row["id"]), "")
        # AI illustrations are not the "genuine photo" this block promises.
        image = None if "/illustration/" in public_id else cloudinary_image_url(public_id)
        if (
            product is None
            or str(row["product_id"]) in picked_products
            or str(row["vendor_id"]) not in ok_vendors
            or str(row["id"]) in demo_listings
            or not image
        ):
            continue
        price = int(row["price_ngwee"])
        compare_at = row.get("compare_at_ngwee")
        compare_at = compare_at if isinstance(compare_at, int) else None
        picked_products.add(str(row["product_id"]))
        pick = {
            "title": str(row.get("title_override") or product.get("name") or "Item")[:120],
            "price_ngwee": price,
            "compare_at_ngwee": compare_at,
            "discount_percent": discount_percent(price, compare_at),
            "image_url": image,
            "item_url": (
                f"{public_site_url()}/en/p/{product['slug']}"
                f"?listing={row['id']}"  # the shop whose price the email shows
                f"&utm_source=email&utm_medium={utm_medium}&utm_campaign={utm_campaign}"
            ),
        }
        picks.append((str(row["id"]), pick))
        if len(picks) == MAX_PICKS:
            break
    return picks
