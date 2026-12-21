"""compare_at (was) price: must exceed the price and be at most 2x it (fake-discount guard)."""

from __future__ import annotations

import pytest
from app.errors import AppError
from app.services.listings.price_guards import assert_compare_at_above_price


def test_none_is_allowed() -> None:
    assert_compare_at_above_price(None, 10_000)


def test_up_to_double_is_allowed() -> None:
    assert_compare_at_above_price(20_000, 10_000)
    assert_compare_at_above_price(10_001, 10_000)


def test_over_double_is_rejected() -> None:
    with pytest.raises(AppError) as exc:
        assert_compare_at_above_price(20_001, 10_000)
    assert exc.value.code == "invalid_compare_at"
    assert exc.value.details["max_multiple"] == 2


def test_not_above_price_still_rejected() -> None:
    with pytest.raises(AppError):
        assert_compare_at_above_price(10_000, 10_000)


def test_legacy_over_cap_not_enforced_when_edit_skips_price() -> None:
    assert_compare_at_above_price(50_000, 10_000, enforce_cap=False)
    with pytest.raises(AppError):
        assert_compare_at_above_price(5_000, 10_000, enforce_cap=False)


def test_create_body_rejects_compare_at_over_double() -> None:
    from app.routers.vendor_listings import ListingCreateRequest
    from pydantic import ValidationError

    base = {
        "product_class": "D",
        "condition": "new",
        "stock_mode": "tracked",
        "stock_qty": 1,
        "price_ngwee": 10_000,
        "mode": "quick_list",
        "title_override": "Test item",
    }
    with pytest.raises(ValidationError) as exc:
        ListingCreateRequest(**base, compare_at_ngwee=20_001)  # type: ignore[arg-type]
    assert "at most 2x" in str(exc.value)
