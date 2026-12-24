"""Thumbnail for each cart line (read only; never touches prices, totals or stock)."""

from __future__ import annotations

import logging
from typing import Any

from app.services.cart.store import service_db_client

logger = logging.getLogger(__name__)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _first_by(client: Any, table: str, key: str, ids: list[str]) -> dict[str, str]:
    """Lowest-position Cloudinary public id per ``key`` value."""
    if not ids:
        return {}
    response = (
        client.table(table)
        .select(f"{key}, cloudinary_public_id, position")
        .in_(key, ids)
        .order("position")
        .execute()
    )
    best: dict[str, tuple[int, str]] = {}
    for row in _rows(response):
        owner = row.get(key)
        public_id = row.get("cloudinary_public_id")
        if not owner or not isinstance(public_id, str) or not public_id.strip():
            continue
        raw_position = row.get("position")
        position = raw_position if isinstance(raw_position, int) else 99
        current = best.get(str(owner))
        if current is None or position < current[0]:
            best[str(owner)] = (position, public_id.strip())
    return {owner: public_id for owner, (_, public_id) in best.items()}


def lookup_cart_line_images(listing_ids: list[str]) -> dict[str, str]:
    """``listing_id`` to the first image public id: the listing's own photo, else its product's.

    Fails soft: a lookup error returns what was found so far and the cart still loads.
    """
    ids = sorted({listing_id for listing_id in listing_ids if listing_id})
    if not ids:
        return {}
    found: dict[str, str] = {}
    try:
        client = service_db_client()
        found = _first_by(client, "listing_images", "listing_id", ids)
        missing = [listing_id for listing_id in ids if listing_id not in found]
        if missing:
            listing_rows = _rows(
                client.table("vendor_listings")
                .select("id, product_id")
                .in_("id", missing)
                .execute()
            )
            product_of = {
                str(row["id"]): str(row["product_id"])
                for row in listing_rows
                if row.get("id") and row.get("product_id")
            }
            product_images = _first_by(
                client, "product_images", "product_id", sorted(set(product_of.values()))
            )
            for listing_id, product_id in product_of.items():
                image = product_images.get(product_id)
                if image:
                    found[listing_id] = image
    except Exception:
        logger.warning("cart.line_images_failed", exc_info=True)
    return found
