"""Price-edit guards shared by ``PATCH /vendor/listings/{id}`` and the bulk price apply.

One implementation, two callers: the single-listing edit and the bulk apply must reject
exactly the same prices, so neither carries its own copy of these rules.
"""

from __future__ import annotations

from typing import Any

from app.errors import AppError
from app.schemas.base import NgweeInt
from app.schemas.vendor_listing import VendorListing
from app.services.listings.field_errors import COMPARE_AT_MAX_MULTIPLE
from pydantic import TypeAdapter, ValidationError

EDITABLE_LISTING_STATUSES = frozenset({"draft", "active", "paused"})

_NGWEE = TypeAdapter(NgweeInt)


def assert_listing_editable(listing: dict[str, Any], *, listing_id: str) -> None:
    status = str(listing.get("status", ""))
    if status not in EDITABLE_LISTING_STATUSES:
        raise AppError(
            code="listing_not_editable",
            message="Listing status does not allow edits",
            http_status=409,
            details={"listing_id": listing_id, "status": status},
        )


def assert_compare_at_above_price(
    compare_at: Any, effective_price: int, *, enforce_cap: bool = True
) -> None:
    """A compare-at (was) price must exceed the price charged, and be at most 2x it."""
    if compare_at is None:
        return
    if int(compare_at) <= int(effective_price):
        raise AppError(
            code="invalid_compare_at",
            message="compare_at_ngwee must be greater than price_ngwee",
            http_status=422,
            details={"message_key": "vendor.listings.errors.submitFailed"},
        )
    if enforce_cap and int(compare_at) > int(effective_price) * COMPARE_AT_MAX_MULTIPLE:
        raise AppError(
            code="invalid_compare_at",
            message="compare_at_ngwee must be at most 2x price_ngwee",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.compare_at_too_high",
                "max_multiple": COMPARE_AT_MAX_MULTIPLE,
            },
        )


def assert_price_allowed(price_ngwee: Any) -> int:
    """Minimum-price rule: a whole number of ngwee, strictly greater than zero."""
    try:
        value = _NGWEE.validate_python(price_ngwee)
        return VendorListing.price_must_be_positive(value)
    except (ValidationError, ValueError) as exc:
        raise AppError(
            code="invalid_price",
            message="price_ngwee must be greater than zero",
            http_status=422,
            details={"message_key": "vendor.listings.errors.submitFailed"},
        ) from exc
