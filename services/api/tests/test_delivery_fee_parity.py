"""The delivery fee does not follow the promise the buyer sees.

The buyer-facing promise is the next working day (``shop_delivery_promise``). The fee is
still priced from the time band of ``delivery_promise`` (cut-off rounds), and it ignores
the shop's closed days. These tests pin that across the cut-offs and on a closed day.

The shop is in chilenje (6 km to kabulonga) so the midday fee (K40) and the evening-peak
fee (K45) differ; with a nearer shop both would sit on the zone floor and prove nothing.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from app.services.logistics import area_pricing as ap
from tests.test_area_pricing import DIST, WED, lusaka

AREA = ap.Area(slug="kabulonga", name="Kabulonga", zone_key="lusaka_a", lat=-15.4, lng=28.3)
ZONE_FEES = {"lusaka_a": 3_000, "lusaka_b": 4_500, "lusaka_c": 6_500}
MIDDAY_FEE = 4_000  # the 12:00 window (tomorrow, or today before 11:00)
EVENING_PEAK_FEE = 4_500  # the 17:00 window (today, 11:00 to 14:00)


@pytest.fixture(autouse=True)
def _stub_loaders(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ap, "load_settings", lambda client: ap.AreaPricingSettings())
    monkeypatch.setattr(
        ap, "load_vendor_areas", lambda client, ids, areas: {i: "chilenje" for i in ids}
    )
    monkeypatch.setattr(ap, "load_distances", lambda client, a, b: DIST)


def _quote(now: datetime, address_type: ap.AddressType = "home") -> ap.AreaQuote:
    client: Any = object()
    return ap.quote_checkout_delivery(
        client,
        areas={"kabulonga": AREA},
        customer_area=AREA,
        delivered_vendor_ids=["v1"],
        zone_fees=ZONE_FEES,
        switches=ap.PricingSwitches(),
        address_type=address_type,
        now=now,
    )


def _fee_if_priced_from_buyer_promise(now: datetime) -> int | None:
    """What the fee would be if it followed the promise the buyer sees (it must not)."""
    promise = ap.shop_delivery_promise(now, "home")
    assert promise is not None
    return ap.quote_address(
        customer_area="kabulonga",
        vendor_areas={"v1": "chilenje"},
        distances=DIST,
        settings=ap.AreaPricingSettings(),
        zone_fees=ZONE_FEES,
        rain=False,
        promise=promise,
    ).total_fee_ngwee


# Wednesday: round one ends 11:00, round two ends 14:00.
@pytest.mark.parametrize(
    ("hh", "mm", "fee"),
    [
        (10, 59, MIDDAY_FEE),
        (11, 0, EVENING_PEAK_FEE),
        (13, 59, EVENING_PEAK_FEE),
        (14, 0, MIDDAY_FEE),
    ],
)
def test_fee_follows_the_cutoff_round_not_the_buyer_promise(hh: int, mm: int, fee: int) -> None:
    now = lusaka(*WED, hh, mm)
    quote = _quote(now)
    assert quote.priced and quote.total_fee_ngwee == fee
    assert quote.promise == ap.delivery_promise(now, "home")
    buyer = ap.shop_delivery_promise(now, "home")
    assert buyer is not None and buyer.day == "tomorrow"
    if (hh, mm) == (11, 0) or (hh, mm) == (13, 59):
        # The buyer is told tomorrow 12:00 (K40 band) but pays the 17:00 round fee.
        assert _fee_if_priced_from_buyer_promise(now) == MIDDAY_FEE != quote.total_fee_ngwee


def test_closed_tomorrow_keeps_the_cutoff_fee() -> None:
    # Tue 10 Nov 2026, 12:00: the shop is closed on Wednesdays, so the buyer is told a later
    # day than a shop open every day, but the fee still comes from the 17:00 round.
    now = lusaka(2026, 11, 10, 12, 0)
    open_days = ["mon", "tue", "thu", "fri", "sat"]
    shown = ap.shop_delivery_promise(now, "home", open_days=open_days)
    plain = ap.shop_delivery_promise(now, "home")
    assert shown is not None and plain is not None
    assert shown.delivery_date > plain.delivery_date
    quote = _quote(now)
    assert quote.total_fee_ngwee == EVENING_PEAK_FEE
    assert _fee_if_priced_from_buyer_promise(now) == MIDDAY_FEE


@pytest.mark.parametrize("address_type", ["home", "work"])
def test_work_and_home_fees_follow_the_cutoff_round(address_type: ap.AddressType) -> None:
    now = lusaka(*WED, 13, 59)
    quote = _quote(now, address_type)
    assert quote.promise == ap.delivery_promise(now, address_type)
    assert quote.priced and quote.total_fee_ngwee is not None
