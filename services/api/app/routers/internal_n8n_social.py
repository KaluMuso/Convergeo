"""Read-only picks for the daily social post workflow (n8n, King approves each post).

Returns up to N real, in-stock listings from ACTIVE vendors only (the three demo
vendors are suspended, so they can never appear). Prices are the real listing price;
nothing here writes, enqueues, or moves money, and nothing is AI generated.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Annotated, Any

from app.deps import get_supabase_client
from app.routers.internal_n8n import _rows, _table, require_internal_n8n_token
from app.services.listings.demo import fetch_demo_listing_ids
from app.services.notifications.templates.whatsapp import format_k
from fastapi import APIRouter, Depends, Query

router = APIRouter(prefix="/internal/n8n/social", tags=["internal-n8n-social"])

SITE_URL = "https://vergeo5.com"
_CANDIDATE_LIMIT = 300


def _in_stock(row: dict[str, Any]) -> bool:
    if row.get("stock_mode") == "always_available":
        return True
    qty = row.get("stock_qty")
    return isinstance(qty, int) and qty > 0


def _is_demo_image(public_id: str) -> bool:
    lowered = public_id.lower()
    return lowered == "demo" or lowered.startswith("demo/") or "/demo/" in lowered


def _square_url(cloud_name: str, public_id: str) -> str:
    # Real listing photo only, cropped square for Instagram (JPEG required there).
    return (
        f"https://res.cloudinary.com/{cloud_name}/image/upload/"
        f"c_fill,g_auto,w_1080,h_1080,f_jpg,q_auto/{public_id}"
    )


def discount_pct(price_ngwee: int, compare_at_ngwee: Any) -> int | None:
    """Whole-number % off, only from a real compare-at above the price."""
    if not isinstance(compare_at_ngwee, int) or compare_at_ngwee <= price_ngwee:
        return None
    pct = (compare_at_ngwee - price_ngwee) * 100 // compare_at_ngwee
    return pct if pct >= 1 else None


def build_social_picks(
    client: Any,
    *,
    count: int,
    exclude: set[str],
    cloud_name: str,
    seed: str | None = None,
) -> dict[str, Any]:
    vendors = {
        str(v["id"]): v
        for v in _rows(
            _table(client, "vendors")
            .select("id, slug, display_name, status")
            .eq("status", "active")
            .execute()
        )
        if v.get("status") == "active"
    }
    listings = [
        row
        for row in _rows(
            _table(client, "vendor_listings")
            .select(
                "id, vendor_id, product_id, title_override, price_ngwee, compare_at_ngwee,"
                " stock_mode, stock_qty, wholesale, status"
            )
            .eq("status", "active")
            .eq("wholesale", False)
            .order("id")
            .limit(_CANDIDATE_LIMIT)
            .execute()
        )
        if row.get("status") == "active"
        and not row.get("wholesale")
        and str(row.get("vendor_id")) in vendors
        and row.get("product_id")
        and str(row.get("id")) not in exclude
        and _in_stock(row)
    ]
    # Same rule as the public catalog: any listing carrying demo/synthetic media is out.
    demo_ids = fetch_demo_listing_ids(client, [str(r["id"]) for r in listings])
    listings = [r for r in listings if str(r["id"]) not in demo_ids]
    product_ids = sorted({str(r["product_id"]) for r in listings})
    listing_ids = [str(r["id"]) for r in listings]
    products: dict[str, dict[str, Any]] = {}
    images: dict[str, str] = {}
    if listing_ids:
        products = {
            str(p["id"]): p
            for p in _rows(
                _table(client, "products")
                .select("id, name, slug, brand, status")
                .in_("id", product_ids)
                .execute()
            )
            if p.get("status") == "active"
        }
        for img in sorted(
            _rows(
                _table(client, "listing_images")
                .select("listing_id, cloudinary_public_id, position")
                .in_("listing_id", listing_ids)
                .execute()
            ),
            key=lambda i: int(i.get("position") or 99),
        ):
            pid = str(img.get("cloudinary_public_id") or "")
            if pid and not _is_demo_image(pid):
                images.setdefault(str(img["listing_id"]), pid)

    eligible = [
        r
        for r in listings
        if str(r["product_id"]) in products
        and str(r["id"]) in images
        and isinstance(r.get("price_ngwee"), int)
        and r["price_ngwee"] > 0
    ]
    # Stable per-day shuffle, then one listing per vendor first so posts are varied.
    rng = random.Random(seed or datetime.now(UTC).strftime("%Y-%m-%d"))
    rng.shuffle(eligible)
    picked: list[dict[str, Any]] = []
    seen_vendors: set[str] = set()
    for row in eligible:
        if len(picked) >= count:
            break
        if str(row["vendor_id"]) not in seen_vendors:
            picked.append(row)
            seen_vendors.add(str(row["vendor_id"]))
    for row in eligible:
        if len(picked) >= count:
            break
        if row not in picked:
            picked.append(row)

    items = []
    for row in picked:
        product = products[str(row["product_id"])]
        vendor = vendors[str(row["vendor_id"])]
        price = int(row["price_ngwee"])
        pct = discount_pct(price, row.get("compare_at_ngwee"))
        items.append(
            {
                "listing_id": str(row["id"]),
                "title": str(row.get("title_override") or product.get("name") or ""),
                "brand": product.get("brand"),
                "vendor_name": str(vendors[str(row["vendor_id"])].get("display_name") or ""),
                "vendor_slug": vendor.get("slug"),
                "price_ngwee": price,
                "price_display": format_k(price),
                "compare_at_display": format_k(int(row["compare_at_ngwee"])) if pct else None,
                "discount_pct": pct,
                "image_url": _square_url(cloud_name, images[str(row["id"])]),
                "link": f"{SITE_URL}/en/p/{product['slug']}",
            }
        )
    return {"count": len(items), "eligible": len(eligible), "items": items}


@router.get("/picks", dependencies=[Depends(require_internal_n8n_token)])
async def social_picks(
    supabase: Annotated[Any, Depends(get_supabase_client)],
    count: Annotated[int, Query(ge=1, le=6)] = 3,
    exclude: Annotated[str, Query(max_length=2000)] = "",
) -> dict[str, Any]:
    from app.settings import get_settings

    skip = {part.strip() for part in exclude.split(",") if part.strip()}
    return build_social_picks(
        supabase,
        count=count,
        exclude=skip,
        cloud_name=get_settings().cloudinary_cloud_name,
    )
