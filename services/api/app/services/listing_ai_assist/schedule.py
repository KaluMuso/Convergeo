"""Fire-and-forget assist jobs after listing/catalog writes (never block vendors)."""

from __future__ import annotations

import logging
from typing import Any

from app.services.listing_ai_assist.duplicate_check import find_catalog_duplicates
from app.services.listing_ai_assist.flags_guard import (
    is_duplicate_check_enabled,
    is_precheck_enabled,
)
from app.services.listing_ai_assist.precheck import run_listing_precheck

logger = logging.getLogger(__name__)

# Attribution for unattended assist runs (not a login user).
SYSTEM_ACTOR_ID = "00000000-0000-0000-0000-000000000001"


async def after_new_canonical_product(
    client: Any,
    *,
    product_id: str,
    name: str,
    brand: str | None,
    category_id: str,
    vendor_id: str,
) -> None:
    if not is_duplicate_check_enabled(client):
        return
    try:
        await find_catalog_duplicates(
            client,
            name=name,
            brand=brand,
            category_id=category_id,
            exclude_product_id=product_id,
            actor_id=SYSTEM_ACTOR_ID,
            vendor_id=vendor_id,
            persist_hints=True,
        )
    except Exception:
        logger.warning("Catalog duplicate assist failed for product %s", product_id, exc_info=True)


async def after_listing_saved(client: Any, *, listing_id: str) -> None:
    if not is_precheck_enabled(client):
        return
    try:
        await run_listing_precheck(client, listing_id=listing_id, actor_id=SYSTEM_ACTOR_ID)
    except Exception:
        logger.warning("Listing pre-check failed for listing %s", listing_id, exc_info=True)