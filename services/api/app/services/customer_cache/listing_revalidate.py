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


_SLUG_LOOKUP_CHUNK = 50  # keeps the PostgREST ?id=in.(...) URL short


def _invalidate_api_caches_and_resolve_slugs(
    service_client: Any, listing_ids: list[str]
) -> list[str]:
    """Batch form of the above: caches are dropped once, slugs are read in chunks."""
    from app.routers.products import invalidate_pdp_memo

    invalidate_pdp_memo()
    try:
        bump_generation()
    except Exception:
        logger.warning("listing_revalidate_generation_bump_failed", exc_info=True)
    slugs: set[str] = set()
    try:
        for start in range(0, len(listing_ids), _SLUG_LOOKUP_CHUNK):
            chunk = listing_ids[start : start + _SLUG_LOOKUP_CHUNK]
            rows = (
                service_client.client.table("vendor_listings")
                .select("product_id")
                .in_("id", chunk)
                .execute()
            )
            product_ids = sorted(
                {str(row["product_id"]) for row in rows.data or [] if row.get("product_id")}
            )
            if not product_ids:
                continue
            products = (
                service_client.client.table("products")
                .select("slug")
                .in_("id", product_ids)
                .execute()
            )
            slugs.update(str(row["slug"]) for row in products.data or [] if row.get("slug"))
    except Exception:
        logger.warning("listing_revalidate_slug_lookup_failed", exc_info=True)
    return sorted(slugs)


async def revalidate_listings_change(service_client: Any, *, listing_ids: list[str]) -> None:
    """``revalidate_listing_change`` for a bulk write: one refresh request for all of them."""
    if not listing_ids:
        return
    slugs = await run_in_threadpool(
        _invalidate_api_caches_and_resolve_slugs, service_client, listing_ids
    )
    tags = [f"listing:{listing_id}" for listing_id in listing_ids]
    tags += ["catalog-listings", "products"]
    tags += [product_cache_tag(slug) for slug in slugs]
    await revalidate_customer_cache(tags=tags)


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
