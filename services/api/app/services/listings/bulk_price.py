from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from app.errors import AppError
from app.services.catalog.listing_price_review import listing_price_review_flags
from app.services.listings.price_guards import (
    assert_compare_at_above_price,
    assert_listing_editable,
    assert_price_allowed,
)
from app.services.moderation.prohibited import screen_listing

AdjustmentKind = Literal["delta_ngwee", "percent_bps"]
MAX_BULK_LISTINGS = 200

SKIP_TIER_PRICING = "tier_pricing"
SKIP_NOT_FOUND = "not_found"
SKIP_NOT_OWNED = "not_owned"
SKIP_REMOVED = "removed_status"
SKIP_INVALID_PRICE = "invalid_new_price"
SKIP_NOT_EDITABLE = "listing_not_editable"
SKIP_COMPARE_AT = "invalid_compare_at"
SKIP_PROHIBITED = "prohibited_listing"
SKIP_NOT_FIXED_PRICE = "not_fixed_price"


@dataclass(frozen=True, slots=True)
class BulkPriceRow:
    listing_id: str
    title: str
    old_price_ngwee: int | None
    new_price_ngwee: int | None
    applied: bool
    skip_reason: str | None
    warnings: list[str]


def _has_tier_pricing(price_tiers: Any) -> bool:
    if not isinstance(price_tiers, list):
        return False
    return len(price_tiers) > 0


def compute_new_price_ngwee(
    *,
    old_price_ngwee: int,
    adjustment_kind: AdjustmentKind,
    adjustment_value: int,
) -> int:
    if adjustment_kind == "delta_ngwee":
        return old_price_ngwee + adjustment_value
    scaled = (Decimal(old_price_ngwee) * (Decimal(10_000) + Decimal(adjustment_value))) / Decimal(
        10_000
    )
    return int(scaled.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _skip(
    listing_id: str,
    title: str,
    reason: str,
    *,
    old: int | None = None,
) -> BulkPriceRow:
    return BulkPriceRow(
        listing_id=listing_id,
        title=title,
        old_price_ngwee=old,
        new_price_ngwee=None,
        applied=False,
        skip_reason=reason,
        warnings=[],
    )


def _category_path(product: Any) -> str | None:
    if not isinstance(product, dict):
        return None
    category = product.get("categories")
    if isinstance(category, dict) and isinstance(category.get("path"), str):
        return str(category["path"])
    return None


def build_bulk_price_rows(
    *,
    listing_ids: list[str],
    listings_by_id: dict[str, dict[str, Any]],
    vendor_id: str,
    adjustment_kind: AdjustmentKind,
    adjustment_value: int,
) -> list[BulkPriceRow]:
    """One row per listing, each run through the same guards as ``PATCH /vendor/listings/{id}``.

    A row with ``skip_reason`` is a guard violation; ``apply`` refuses the whole batch if any
    row has one. Floor/typical-price findings are warnings only (as on the single edit).
    """
    rows: list[BulkPriceRow] = []
    for listing_id in listing_ids[:MAX_BULK_LISTINGS]:
        listing = listings_by_id.get(listing_id)
        # A listing of another vendor looks exactly like a missing one: never confirm it exists.
        if listing is None or str(listing.get("vendor_id")) != vendor_id:
            rows.append(_skip(listing_id, "", SKIP_NOT_FOUND))
            continue
        product = listing.get("products")
        product_name = product.get("name") if isinstance(product, dict) else None
        title = str(listing.get("title_override") or product_name or "")
        old = listing.get("price_ngwee")
        old_price = int(old) if isinstance(old, int) and not isinstance(old, bool) else None

        try:
            assert_listing_editable(listing, listing_id=listing_id)
        except AppError:
            reason = SKIP_REMOVED if listing.get("status") == "removed" else SKIP_NOT_EDITABLE
            rows.append(_skip(listing_id, title, reason, old=old_price))
            continue
        if str(listing.get("pricing_mode") or "fixed") != "fixed":
            rows.append(_skip(listing_id, title, SKIP_NOT_FIXED_PRICE, old=old_price))
            continue
        if _has_tier_pricing(listing.get("price_tiers")):
            rows.append(_skip(listing_id, title, SKIP_TIER_PRICING, old=old_price))
            continue
        if old_price is None or old_price <= 0:
            rows.append(_skip(listing_id, title, SKIP_INVALID_PRICE, old=old_price))
            continue
        if not screen_listing(title=title).allowed:
            rows.append(_skip(listing_id, title, SKIP_PROHIBITED, old=old_price))
            continue
        new_price = compute_new_price_ngwee(
            old_price_ngwee=old_price,
            adjustment_kind=adjustment_kind,
            adjustment_value=adjustment_value,
        )
        try:
            assert_price_allowed(new_price)
        except AppError:
            rows.append(_skip(listing_id, title, SKIP_INVALID_PRICE, old=old_price))
            continue
        try:
            assert_compare_at_above_price(listing.get("compare_at_ngwee"), new_price)
        except AppError:
            rows.append(_skip(listing_id, title, SKIP_COMPARE_AT, old=old_price))
            continue
        rows.append(
            BulkPriceRow(
                listing_id=listing_id,
                title=title,
                old_price_ngwee=old_price,
                new_price_ngwee=new_price,
                applied=True,
                skip_reason=None,
                warnings=listing_price_review_flags(
                    price_ngwee=new_price,
                    category_path=_category_path(product),
                    title=title or None,
                ),
            )
        )
    return rows
