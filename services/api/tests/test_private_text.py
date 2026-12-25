"""Service job text loses contacts and street addresses, and keeps ordinary job words."""

from __future__ import annotations

import time
from typing import Any

import pytest
from app.errors import AppError
from app.services.moderation.contact_strip import NOTICE_TOKEN
from app.services.moderation.private_text import (
    phone_free,
    public_shop_row,
    require_phone_free,
    strip_private,
)


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("Call 0977 123 456 please", "0977"),
        ("Ring the office 0211 234 567 today", "0211"),
        ("My line is +260 211 234567", "234567"),
        ("WhatsApp +44 20 7946 0958", "7946"),
        ("Come to Plot 1234, Woodlands", "1234"),
        ("Stand No. 45/B Chalala", "45/B"),
        ("We are at house no 12 Kabulonga", "12"),
        ("Meet at Flat 7 near the market", "7"),
        ("H/No 88 Libala", "88"),
        ("It is 12 Cairo Road, town", "12 Cairo Road"),
        ("Come to 4 great east rd", "4 great east rd"),
        ("Write to me@example.com", "example"),
        ("Call 0977123456 24/7 please", "0977123456"),
        ("Call 0977123456 0966123456", "0966123456"),
        ("Call me on 0977123456 - 3 rooms to paint", "0977123456"),
        ("0977 123 456 7am", "0977"),
        ("0211234567 5pm", "0211234567"),
        ("Call 0571234567", "0571234567"),
        ("Call 057 123 4567", "4567"),
        ("Call 0977,123,456", "0977"),
        ("Call 0977–123–456", "0977"),
        ("Call 0977_123_456", "0977"),
        ("WhatsApp0977123456", "0977123456"),
        ("Come to Flat B4 at the back", "B4"),
        ("Farm 123 Chisamba", "123"),
        ("Call 00260977123456", "977123456"),
        ("Call (0977) 123456", "123456"),
        ("Call 0977/123/456", "0977"),
        ("Call +260 (97) 7123456", "7123456"),
        ("Call 0977*123*456 or 0977|123|456", "0977"),
        ("0977 me@example.com 123 456", "123 456"),
    ],
)
def test_private_details_are_removed(text: str, hidden: str) -> None:
    result = strip_private(text)
    assert hidden not in result.clean_text
    assert result.hit_count >= 1
    assert strip_private(text, NOTICE_TOKEN).clean_text.count(NOTICE_TOKEN) >= 1


@pytest.mark.parametrize(
    "text",
    [
        "Fix 2 taps and a shower in Woodlands, Lusaka",
        "Clean the house 3 times a week",
        "Paint a flat 2 bedrooms and 1 bathroom",
        "Budget is K2 500 or ZMW 250000",
        "Install a 3 way valve and a 100 litre geyser",
        "Fill 3 potholes on the road outside",
        "Plough a farm 5 hectares and a plot 10 metres wide",
        "Put up 12 new street lights",
        "Service a 2015 Toyota with 120000 km",
        "Cater for 150 guests on 24/12/2026 at 14:00",
        "Come on 09/12/2026 14:00 or 07.01.27 08:30",
    ],
)
def test_ordinary_job_words_stay(text: str) -> None:
    assert strip_private(text).clean_text == text


def test_a_provider_may_say_where_the_shop_is_but_not_the_number() -> None:
    text = "Visit us at Plot 12 Cairo Road or call 0977 123 456"
    assert strip_private(text, keep_addresses=True).clean_text == (
        "Visit us at Plot 12 Cairo Road or call"
    )


def test_empty_text_is_fine() -> None:
    assert strip_private(None).clean_text == ""
    assert strip_private("  ").hit_count == 0


@pytest.mark.parametrize(
    ("name", "shown"),
    [
        ("Joe Plumbing 0977 123 456", "Joe Plumbing"),
        ("Joe Plumbing 977123456", "Joe Plumbing"),
        ("Lusaka Tools.com", "Lusaka Tools.com"),
        ("Shop 24/7 since 1998", "Shop 24/7 since 1998"),
        (None, None),
    ],
)
def test_a_shop_name_keeps_everything_but_a_phone_number(name: str | None, shown: Any) -> None:
    assert phone_free(name) == shown


def test_a_name_that_is_only_a_number_is_refused_but_an_old_one_still_shows_something() -> None:
    assert require_phone_free(" Joe 0977123456 ", "display_name") == "Joe"
    with pytest.raises(AppError) as refused:
        require_phone_free("0977123456", "display_name")
    assert refused.value.details == {"field": "display_name"}
    assert public_shop_row({"display_name": "0977123456"}) == {"display_name": "—"}


def test_a_public_shop_row_has_no_number_in_any_text() -> None:
    row = public_shop_row(
        {
            "id": "v1",
            "display_name": "Joe 0977123456",
            "description": None,
            "vendor_locations": [{"landmark": "Near Shoprite 0977123456", "address": None}],
        }
    )
    assert row == {
        "id": "v1",
        "display_name": "Joe",
        "description": None,
        "vendor_locations": [{"landmark": "Near Shoprite", "address": None}],
    }


def test_many_numbers_written_together_are_removed_quickly() -> None:
    started = time.perf_counter()
    result = strip_private("0977123456" * 1000)
    assert not any(char.isdigit() for char in result.clean_text)
    assert time.perf_counter() - started < 5
