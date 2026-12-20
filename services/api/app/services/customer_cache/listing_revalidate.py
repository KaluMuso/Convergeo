"""Refresh cached customer pages after a vendor listing changes."""

from __future__ import annotations

import logging
from typing import Any

from app.services.customer_cache.revalidate import revalidate_customer_cache
from app.services.customer_cache.review_tags import product_cache_tag

logger = logging.getLogger(__name__)


def listing_change_tags(*, listing_id: str, product_slug: str | None) -> list[str]:
    """Tags kept in sync with the customer fetches (pdp, standalone listing, category grid)."""
    tags = [f"listing:{listing_id}", "catalog-listings", "products"]
    if product_slug:
        tags.append(product_cache_tag(product_slug))
    return tags


async def revalidate_listing_change(
    service_client: Any, *, listing_id: str, product_id: str | None
) -> None:
    """Fire-and-forget. A failure here must never fail the vendor's save."""
    slug: str | None = None
    try:
        if not product_id:
            row = (
                service_client.client.table("vendor_listings")
                .select("product_id")
                .eq("id", listing_id)
                .maybe_single()
                .execute()
            )
            row_data = getattr(row, "data", None)
            if isinstance(row_data, dict):
                product_id = row_data.get("product_id")
        if product_id:
            response = (
                service_client.client.table("products")
                .select("slug")
                .eq("id", product_id)
                .maybe_single()
                .execute()
            )
            data = getattr(response, "data", None)
            if isinstance(data, dict):
                slug = data.get("slug")
    except Exception:
        logger.warning("listing_revalidate_slug_lookup_failed", exc_info=True)
    await revalidate_customer_cache(
        tags=listing_change_tags(listing_id=listing_id, product_slug=slug)
    )
