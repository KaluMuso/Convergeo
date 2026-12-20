"""Refresh cached customer pages after a vendor listing changes."""

from __future__ import annotations

import logging
from typing import Any

from app.core.catalog_cache_gen import bump_generation
from app.services.customer_cache.revalidate import revalidate_customer_cache
from app.services.customer_cache.review_tags import product_cache_tag
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


def listing_change_tags(*, listing_id: str, product_slug: str | None) -> list[str]:
    """Tags kept in sync with the customer fetches (pdp, standalone listing, category grid)."""
    tags = [f"listing:{listing_id}", "catalog-listings", "products"]
    if product_slug:
        tags.append(product_cache_tag(product_slug))
    return tags


def _invalidate_api_caches_and_resolve_slug(
    service_client: Any, listing_id: str, product_id: str | None
) -> str | None:
    """Blocking work (cache writes, Supabase reads); run it in a worker thread."""
    from app.routers.products import invalidate_pdp_memo

    invalidate_pdp_memo()
    try:
        bump_generation()
    except Exception:
        logger.warning("listing_revalidate_generation_bump_failed", exc_info=True)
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
                return data.get("slug")
    except Exception:
        logger.warning("listing_revalidate_slug_lookup_failed", exc_info=True)
    return None


async def revalidate_listing_change(
    service_client: Any, *, listing_id: str, product_id: str | None
) -> None:
    """Fire-and-forget. A failure here must never fail the vendor's save.

    API read caches go first: refreshing the customer pages while the API still serves a
    30 s product memo or a 45 s catalog candidate list would just re-cache the old data.
    Starlette awaits async background tasks on the event loop, so the blocking part runs
    in the thread pool.
    """
    slug = await run_in_threadpool(
        _invalidate_api_caches_and_resolve_slug, service_client, listing_id, product_id
    )
    await revalidate_customer_cache(
        tags=listing_change_tags(listing_id=listing_id, product_slug=slug)
    )
