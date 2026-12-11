from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.listings.demo import fetch_demo_listing_ids


@dataclass(frozen=True, slots=True)
class VendorCoachStats:
    listings_without_photos: int = 0
    out_of_stock_listings: int = 0
    slow_response_orders: int = 0
    pending_orders: int = 0
    top_viewed_product_title: str | None = None
    top_viewed_product_views: int = 0


@dataclass
class _MutableCoachStats:
    listings_without_photos: int = 0
    out_of_stock_listings: int = 0
    slow_response_orders: int = 0
    pending_orders: int = 0
    top_viewed_product_title: str | None = None
    top_viewed_product_views: int = 0

    def frozen(self) -> VendorCoachStats:
        return VendorCoachStats(
            listings_without_photos=self.listings_without_photos,
            out_of_stock_listings=self.out_of_stock_listings,
            slow_response_orders=self.slow_response_orders,
            pending_orders=self.pending_orders,
            top_viewed_product_title=self.top_viewed_product_title,
            top_viewed_product_views=self.top_viewed_product_views,
        )


def _rows(response: Any) -> list[dict[str, Any]]:
    data = response.data if response is not None else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _table(client: Any, name: str) -> Any:
    return client.client.table(name)


def _confirm_sla_minutes(client: Any) -> int:
    response = (
        _table(client, "platform_config")
        .select("value")
        .eq("key", "vendor_confirm_sla_minutes")
        .maybe_single()
        .execute()
    )
    data = response.data if response is not None else None
    if isinstance(data, dict):
        value = data.get("value")
        if isinstance(value, int) and value > 0:
            return value
        if isinstance(value, str) and value.isdigit() and int(value) > 0:
            return int(value)
    return 120


def _is_demo_image(public_id: str) -> bool:
    lowered = public_id.lower()
    return lowered == "demo" or lowered.startswith("demo/") or "/demo/" in lowered


def _listing_has_real_photo(
    listing_id: str,
    images_by_listing: dict[str, list[dict[str, Any]]],
    demo_listing_ids: set[str],
) -> bool:
    if listing_id in demo_listing_ids:
        return False
    for image in images_by_listing.get(listing_id, []):
        public_id = image.get("cloudinary_public_id")
        if isinstance(public_id, str) and public_id.strip() and not _is_demo_image(public_id):
            return True
    return False


def collect_coach_stats_for_vendors(
    client: Any,
    *,
    vendors: list[dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, VendorCoachStats]:
    """Aggregate coach metrics for the given active vendors (keyed by vendor id)."""
    if not vendors:
        return {}

    instant = now or datetime.now(UTC)
    vendor_ids = sorted({str(v["id"]) for v in vendors if v.get("id")})
    buckets = {vid: _MutableCoachStats() for vid in vendor_ids}

    listings = _rows(
        _table(client, "vendor_listings")
        .select("id, vendor_id, title_override, stock_mode, stock_qty, status, products(name)")
        .in_("vendor_id", vendor_ids)
        .eq("status", "active")
        .execute()
    )
    listing_ids = [str(row["id"]) for row in listings if row.get("id")]
    raw_client = client.client if hasattr(client, "client") else client
    demo_listing_ids = fetch_demo_listing_ids(raw_client, listing_ids)
    images_by_listing: dict[str, list[dict[str, Any]]] = {}
    if listing_ids:
        for image in _rows(
            _table(client, "listing_images")
            .select("listing_id, cloudinary_public_id, position")
            .in_("listing_id", listing_ids)
            .execute()
        ):
            lid = str(image.get("listing_id") or "")
            if lid:
                images_by_listing.setdefault(lid, []).append(image)

    listing_title: dict[str, str] = {}
    for listing in listings:
        vid = str(listing.get("vendor_id") or "")
        if vid not in buckets:
            continue
        lid = str(listing.get("id") or "")
        product = listing.get("products") if isinstance(listing.get("products"), dict) else {}
        listing_title[lid] = str(listing.get("title_override") or product.get("name") or "Listing")
        if not _listing_has_real_photo(lid, images_by_listing, demo_listing_ids):
            buckets[vid].listings_without_photos += 1
        stock_mode = listing.get("stock_mode")
        stock_qty = listing.get("stock_qty")
        if stock_mode == "tracked" and isinstance(stock_qty, int) and stock_qty <= 0:
            buckets[vid].out_of_stock_listings += 1

    sla_minutes = _confirm_sla_minutes(client)
    slow_cutoff = (instant - timedelta(minutes=sla_minutes)).isoformat()
    for order in _rows(
        _table(client, "orders")
        .select("id, vendor_id, status, created_at")
        .in_("vendor_id", vendor_ids)
        .in_("status", ["placed", "confirmed", "processing"])
        .execute()
    ):
        vid = str(order.get("vendor_id") or "")
        if vid not in buckets:
            continue
        buckets[vid].pending_orders += 1
        status = str(order.get("status") or "")
        created_at = str(order.get("created_at") or "")
        if status == "placed" and created_at and created_at <= slow_cutoff:
            buckets[vid].slow_response_orders += 1

    analytics_from = (instant - timedelta(days=7)).date().isoformat()
    listing_views: dict[str, int] = {}
    listing_id_set = set(listing_ids)
    for row in _rows(
        _table(client, "listing_analytics")
        .select("listing_id, pdp_views, day")
        .gte("day", analytics_from)
        .execute()
    ):
        lid = str(row.get("listing_id") or "")
        if lid not in listing_id_set:
            continue
        views = row.get("pdp_views")
        if isinstance(views, int) and views > 0:
            listing_views[lid] = listing_views.get(lid, 0) + views

    for listing in listings:
        vid = str(listing.get("vendor_id") or "")
        lid = str(listing.get("id") or "")
        views = listing_views.get(lid, 0)
        if views <= 0 or vid not in buckets:
            continue
        bucket = buckets[vid]
        if views > bucket.top_viewed_product_views:
            bucket.top_viewed_product_views = views
            bucket.top_viewed_product_title = listing_title.get(lid, "Listing")

    return {vid: bucket.frozen() for vid, bucket in buckets.items()}