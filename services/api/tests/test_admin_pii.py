from __future__ import annotations

import pytest
from app.core.admin_pii import (
    mask_phone_last4,
    normalise_zm_phone,
    phone_ilike_pattern,
    phone_matches,
)


@pytest.mark.parametrize(
    "raw", ["0971234567", "971234567", "260971234567", "+260971234567", "+260 97 123 4567"]
)
def test_complete_number_in_any_format_normalises(raw: str) -> None:
    assert normalise_zm_phone(raw) == "+260971234567"


@pytest.mark.parametrize("raw", ["04567", "1234567", "+26097", "", "abc", "2609712345678"])
def test_incomplete_number_does_not_normalise(raw: str) -> None:
    assert normalise_zm_phone(raw) is None


def test_contacting_admin_keeps_partial_search() -> None:
    assert phone_ilike_pattern("97123", full=True) == "%97123%"
    assert phone_ilike_pattern("+260 971", full=True) == "%260971%"
    # A number typed the local way matches the stored +260 number.
    assert phone_ilike_pattern("0971234567", full=True) == "%260971234567%"
    # Four digits can be the end of a number, so they are left as typed.
    assert phone_ilike_pattern("0712", full=True) == "%0712%"


def test_masked_admin_can_search_only_complete_or_last_four() -> None:
    assert phone_ilike_pattern("0971234567", full=False) == "%260971234567"
    assert phone_ilike_pattern("+260971234567", full=False) == "%260971234567"
    assert phone_ilike_pattern("4567", full=False) == "%4567"
    for partial in ("97123", "04567", "456", "14567", "260971", "%"):
        assert phone_ilike_pattern(partial, full=False) is None


def test_phone_matches_follows_the_same_rule() -> None:
    stored = "+260971234567"
    assert phone_matches(stored, "97123", full=True)
    assert not phone_matches(stored, "97123", full=False)
    assert phone_matches(stored, "0971234567", full=False)
    assert phone_matches(stored, "4567", full=False)
    assert not phone_matches(stored, "4568", full=False)
    assert not phone_matches(None, "4567", full=False)


def test_mask_keeps_last_four() -> None:
    assert mask_phone_last4("+260971234567") == "••••4567"
    assert mask_phone_last4("123") == "••••"


@pytest.mark.parametrize("full", [True, False])
@pytest.mark.parametrize(
    "text", ["Shop 24", "Chanda 2", "a1bcdefa", "a1b2c3d4", "31313131-x", "97%"]
)
def test_text_that_is_not_a_phone_never_searches_the_phone_field(text: str, full: bool) -> None:
    assert phone_ilike_pattern(text, full=full) is None
    assert not phone_matches("+260971234567", text, full=full)


def test_phone_looking_text_with_separators_still_searches() -> None:
    assert phone_ilike_pattern("(097) 123-4567", full=True) == "%260971234567%"
    assert phone_ilike_pattern("+260 97 123 4567", full=False) == "%260971234567"
