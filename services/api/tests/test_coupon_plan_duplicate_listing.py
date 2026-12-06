"""A coupon must never be allocated to orders twice when one listing is on two cart lines.

Orders take their coupon discount per cart line by listing id. Two priced lines of
one listing (two variants, or an offer line split in two) each took the listing's
whole share, so the orders summed to less than the payment amount and the Mobile
Money collection could never settle. The plan is refused before any order is written.
"""

from __future__ import annotations

import pytest
from app.errors import AppError
from app.services.orders.create import CartLineInput, CouponOrderPlan, _validate_coupon_plan

VENDOR = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
LISTING = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"


def _line(cart_item_id: str, listing_id: str, qty: int, unit_price_ngwee: int) -> CartLineInput:
    return CartLineInput(
        cart_item_id=cart_item_id,
        listing_id=listing_id,
        vendor_id=VENDOR,
        qty=qty,
        unit_price_ngwee=unit_price_ngwee,
        title_snapshot="Item",
    )


def _plan(line_discounts: dict[str, int]) -> CouponOrderPlan:
    return CouponOrderPlan(
        coupon_id="c-1",
        funder="vendor",
        discount_ngwee=sum(line_discounts.values()),
        line_discounts=line_discounts,
    )


def test_two_lines_of_one_listing_are_refused() -> None:
    lines = [_line("c1", LISTING, 1, 600), _line("c2", LISTING, 1, 400)]
    plan = _plan({LISTING: 200})
    # Orders would take 200 on each line (400) against a 200 checkout discount.
    with pytest.raises(AppError) as excinfo:
        _validate_coupon_plan(plan, session_discount=200, cart_lines=lines)
    assert excinfo.value.code == "coupon.changed"


def test_one_line_per_listing_still_passes() -> None:
    lines = [_line("c1", LISTING, 1, 600), _line("c2", OTHER, 1, 400)]
    plan = _plan({LISTING: 120, OTHER: 80})
    _validate_coupon_plan(plan, session_discount=200, cart_lines=lines)
