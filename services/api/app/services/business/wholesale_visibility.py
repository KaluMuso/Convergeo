"""Wholesale listing visibility for customer discovery (D28/D36).

Cart and checkout pricing stay retail-only; this module only decides which
listings and tier fields appear on browse/PDP responses.
"""

from __future__ import annotations

from typing import Any

from app.services.business.access import ANON_ACCESS, BusinessAccess

PriceTierRow = dict[str, Any]


def normalize_price_tiers(raw: Any) -> list[PriceTierRow]:
    if not isinstance(raw, list):
        return []
    tiers: list[PriceTierRow] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        min_qty = entry.get("min_qty")
        price_ngwee = entry.get("price_ngwee")
        if (
            isinstance(min_qty, int)
            and min_qty > 0
            and isinstance(price_ngwee, int)
            and price_ngwee > 0
        ):
            tiers.append({"min_qty": min_qty, "price_ngwee": price_ngwee})
    tiers.sort(key=lambda row: row["min_qty"])
    return tiers


def listing_visible_in_consumer_catalog(row: dict[str, Any], access: BusinessAccess) -> bool:
    """Whether a listing may appear on a generic customer catalogue surface."""
    if not row.get("wholesale"):
        return True
    return access.eligible


def tier_fields_for_listing(
    row: dict[str, Any], access: BusinessAccess
) -> list[PriceTierRow] | None:
    if not access.eligible:
        return None
    tiers = normalize_price_tiers(row.get("price_tiers"))
    return tiers if tiers else None


def require_wholesale_feed_access(access: BusinessAccess = ANON_ACCESS) -> None:
    from app.errors import AppError

    if not access.eligible:
        raise AppError(
            code="supplies.gate.forbidden",
            message="Wholesale catalogue requires a verified business buyer account",
            http_status=403,
            details={"message_key": "supplies.gate.forbidden"},
        )