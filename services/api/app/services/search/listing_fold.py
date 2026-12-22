"""One card per product when its live listing is also a search hit.

The lookup runs once on every routable hit. The fold runs on the list being
shown, after the kind, category and price filters, so a listing that a filter
removed never takes its catalogue product with it.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class _Hit(Protocol):
    entity_kind: str
    entity_id: str


def listing_product_ids(client: Any, hits: Sequence[_Hit]) -> dict[str, str]:
    """Listing id to product id, for listings whose product is also a hit.

    Fails soft: with no answer nothing is folded.
    """
    listing_ids = [hit.entity_id for hit in hits if hit.entity_kind == "listing"]
    product_ids = {hit.entity_id for hit in hits if hit.entity_kind == "product"}
    if not listing_ids or not product_ids:
        return {}
    try:
        response = (
            client.table("vendor_listings")
            .select("id, product_id")
            .in_("id", listing_ids)
            .execute()
        )
    except Exception:
        logger.warning("search.listing_product_lookup_failed", exc_info=True)
        return {}
    data = getattr(response, "data", None)
    return {
        str(row["id"]): str(row["product_id"])
        for row in (data if isinstance(data, list) else [])
        if isinstance(row, dict) and row.get("id") and str(row.get("product_id")) in product_ids
    }


def fold_listed_products[T: _Hit](hits: list[T], listing_products: Mapping[str, str]) -> list[T]:
    """Drop a product when one of its listings is in this same list."""
    if not listing_products:
        return list(hits)
    covered = {
        listing_products[hit.entity_id]
        for hit in hits
        if hit.entity_kind == "listing" and hit.entity_id in listing_products
    }
    return [
        hit for hit in hits if not (hit.entity_kind == "product" and hit.entity_id in covered)
    ]
