"""Normalize vendor_listings.price_tiers for API responses (display only)."""

from __future__ import annotations

from typing import Any

PriceTierRow = dict[str, int]


def normalized_price_tiers(raw: Any) -> list[PriceTierRow] | None:
    if not isinstance(raw, list) or not raw:
        return None
    tiers: list[PriceTierRow] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        min_qty = entry.get("min_qty")
        price_ngwee = entry.get("price_ngwee")
        if not isinstance(min_qty, int) or not isinstance(price_ngwee, int):
            continue
        if min_qty < 1 or price_ngwee < 1:
            continue
        tiers.append({"min_qty": min_qty, "price_ngwee": price_ngwee})
    if not tiers:
        return None
    tiers.sort(key=lambda tier: tier["min_qty"])
    return tiers


def price_tiers_for_response(
    row: dict[str, Any], *, include_wholesale: bool
) -> list[PriceTierRow] | None:
    """Expose tiers only to wholesale-eligible callers (D28)."""
    if not include_wholesale:
        return None
    if not bool(row.get("wholesale")) and not row.get("price_tiers"):
        return None
    return normalized_price_tiers(row.get("price_tiers"))