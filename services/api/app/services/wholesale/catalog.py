"""Read model for the supplies (wholesale) pages.

Pure shaping + one query helper. Visibility mirrors the retail PDP rules turned
inside out: only ACTIVE wholesale listings from ACTIVE vendors, never demo
inventory, launch product classes A/B only. Prices come straight from the
listing row; the cart re-derives them server-side for the actual buyer.
"""

from __future__ import annotations

from typing import Any

from app.services.cart.grouping import listing_display_title
from app.services.listings.availability import is_listing_available
from app.services.listings.demo import fetch_demo_listing_ids, fetch_demo_only_vendor_ids

SUPPLIES_MAX_ROWS = 200
RELEASED_CLASSES = frozenset({"A", "B"})

SELECT = (
    "id, vendor_id, product_id, title_override, price_ngwee, moq, price_tiers, "
    "product_class, stock_mode, stock_qty, min_steps, fulfilment_mode, "
    "vendor_capacity_per_week, sale_unit, unit_step_milli, status, wholesale, created_at, "
    "condition, lead_time_days, "
    "vendors!inner(id, slug, display_name, status), "
    "products(name, status), "
    "listing_images(cloudinary_public_id, position)"
)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


def _nested(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [r for r in value if isinstance(r, dict)]
    return [value] if isinstance(value, dict) else []


def normalise_tiers(raw: Any) -> list[dict[str, int]]:
    """Valid ``{min_qty, price_ngwee}`` tiers, ascending; junk entries dropped."""
    if not isinstance(raw, list):
        return []
    tiers: dict[int, int] = {}
    for tier in raw:
        if not isinstance(tier, dict):
            continue
        qty, price = tier.get("min_qty"), tier.get("price_ngwee")
        if (
            isinstance(qty, int)
            and not isinstance(qty, bool)
            and isinstance(price, int)
            and not isinstance(price, bool)
            and qty >= 1
            and price > 0
        ):
            tiers[qty] = price
    return [{"min_qty": q, "price_ngwee": tiers[q]} for q in sorted(tiers)]


def best_price_ngwee(base_price_ngwee: int, tiers: list[dict[str, int]]) -> int:
    return min([base_price_ngwee, *(t["price_ngwee"] for t in tiers)])


def _product_visible(row: dict[str, Any]) -> bool:
    """Canonical product moderation gate (same rule as cart ``apply_product_gate``)."""
    return all(p.get("status") in (None, "active") for p in _nested(row.get("products")))


def _eligible_row(row: dict[str, Any]) -> bool:
    vendor = _nested(row.get("vendors"))
    return _product_visible(row) and (
        row.get("status") == "active"
        and row.get("wholesale") is True
        and bool(vendor)
        and vendor[0].get("status") == "active"
        and str(row.get("product_class") or "A") in RELEASED_CLASSES
        and int(row.get("price_ngwee") or 0) > 0
        and listing_display_title(row) is not None
    )


def shape_item(row: dict[str, Any]) -> dict[str, Any]:
    vendor = _nested(row.get("vendors"))[0]
    images = sorted(
        (
            i
            for i in _nested(row.get("listing_images"))
            if isinstance(i.get("cloudinary_public_id"), str) and i["cloudinary_public_id"].strip()
        ),
        key=lambda i: int(i.get("position") or 0),
    )
    tiers = normalise_tiers(row.get("price_tiers"))
    base = int(row["price_ngwee"])
    moq = max(1, int(row.get("moq") or 1))
    stock_qty = row.get("stock_qty")
    capacity = row.get("vendor_capacity_per_week")
    return {
        "id": str(row["id"]),
        "title": listing_display_title(row),
        "vendor_name": str(vendor.get("display_name") or "").strip(),
        "vendor_slug": vendor.get("slug") or None,
        "image_public_ids": [str(i["cloudinary_public_id"]).strip() for i in images],
        "moq": moq,
        "base_price_ngwee": base,
        "best_price_ngwee": best_price_ngwee(base, tiers),
        "tiers": tiers,
        "sale_unit": str(row.get("sale_unit") or "each"),
        "condition": str(row.get("condition") or "new"),
        "product_class": str(row.get("product_class") or "A"),
        "stock_mode": str(row.get("stock_mode") or "tracked"),
        "stock_qty": int(stock_qty) if isinstance(stock_qty, int) else None,
        "unit_step_milli": int(row.get("unit_step_milli") or 1000),
        "min_steps": int(row.get("min_steps") or 1),
        "lead_time_days": row["lead_time_days"]
        if isinstance(row.get("lead_time_days"), int)
        else None,
        "vendor_capacity_per_week": int(capacity) if isinstance(capacity, int) else None,
        "in_stock": is_listing_available(
            str(row.get("stock_mode") or "tracked"),
            int(stock_qty) if isinstance(stock_qty, int) else None,
            min_steps=int(row.get("min_steps") or 1),
            moq=moq,
            product_class=str(row.get("product_class") or "A"),
            fulfilment_mode=str(row.get("fulfilment_mode") or "stocked"),
            vendor_capacity_per_week=int(capacity) if isinstance(capacity, int) else None,
        ),
    }


def _public_rows(client: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [r for r in rows if _eligible_row(r)]
    demo = fetch_demo_listing_ids(client, [str(r["id"]) for r in rows])
    demo_vendors = fetch_demo_only_vendor_ids(
        client, sorted({str(r["vendor_id"]) for r in rows if r.get("vendor_id")})
    )
    return [
        r for r in rows if str(r["id"]) not in demo and str(r.get("vendor_id")) not in demo_vendors
    ]


def list_supplies(
    client: Any, *, cursor: int = 0, limit: int = 24
) -> tuple[list[dict[str, Any]], int | None]:
    """One page of public supplies plus the next raw-scan cursor (None = end).

    The cursor is a position in the newest-first scan of active wholesale rows,
    not in the filtered list, so rows dropped by moderation/demo filters never
    hide older eligible inventory. Scans in SUPPLIES_MAX_ROWS batches until the
    page is full or the table is exhausted.
    """
    items: list[dict[str, Any]] = []
    pos = max(0, cursor)
    while len(items) < limit:
        response = (
            client.table("vendor_listings")
            .select(SELECT)
            .eq("status", "active")
            .eq("wholesale", True)
            .eq("vendors.status", "active")
            .order("created_at", desc=True)
            .order("id", desc=True)
            .range(pos, pos + SUPPLIES_MAX_ROWS - 1)
            .execute()
        )
        raw = _rows(response)
        if not raw:
            return items, None
        visible = _public_rows(client, raw)
        room = limit - len(items)
        if len(visible) > room:
            # Resume right after the last row we return, not after the batch.
            last = visible[room - 1]
            offset = next(i for i, r in enumerate(raw) if r["id"] == last["id"]) + 1
            items.extend(shape_item(r) for r in visible[:room])
            return items, pos + offset
        items.extend(shape_item(r) for r in visible)
        pos += len(raw)
        if len(raw) < SUPPLIES_MAX_ROWS:
            return items, None
    return items, pos


def get_supply(client: Any, listing_id: str) -> dict[str, Any] | None:
    """One public supply, or None when absent/hidden (callers answer one 404)."""
    response = (
        client.table("vendor_listings")
        .select(SELECT)
        .eq("id", listing_id)
        .eq("status", "active")
        .eq("wholesale", True)
        .eq("vendors.status", "active")
        .limit(1)
        .execute()
    )
    rows = _public_rows(client, _rows(response))
    return shape_item(rows[0]) if rows else None
