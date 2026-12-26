"""Free text on a service job, without phone numbers or a street address.

On a service job the two sides see each other's number, and the provider sees the address,
only after payment. Until then the text either side writes must not carry them. This is
stricter than :func:`strip_contacts`, which reviews and questions share: it also hides
landlines, foreign numbers and house or plot addresses.

A filter can't catch every wording. It covers the common ones; the forms also ask people not
to write these details.
"""

from __future__ import annotations

import re
from typing import Any

from app.errors import AppError
from app.services.moderation.contact_strip import StripResult, strip_contacts

_SEP = r"[\s.,\-‑–—_/()*|]{0,3}"
# ``09/12/2026 14:00`` starts like a mobile number.
_NOT_A_DATE = r"(?!(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2])[/.\-](?:20)?\d{2}(?!\d))"
#: Zambian mobiles and landlines (``0977 123 456``, ``+260 211 234567``) and foreign numbers with
#: ``+`` or ``00``. A Zambian number has a fixed length, so digits written right after it
#: (``0977123456 24/7``) don't hide it.
_PHONE_RE = re.compile(
    rf"(?<![0-9]){_NOT_A_DATE}(?:(?:\+|00)?{_SEP}260|0){_SEP}[2579](?:{_SEP}\d){{8}}"
    rf"|(?<![A-Za-z0-9])(?:\+|00)\d(?:{_SEP}\d){{7,14}}(?!\d)"
)
# A counted thing, not a house number: "clean the house 3 times", "flat 2 bedrooms".
_NOT_A_COUNT = (
    r"(?!\s*(?:x\b|by\b|bed|room|bath|toilet|door|window|floor|store|time|day|hour|week|month"
    r"|people|person|men|man\b|m\b|m2|sqm|metre|meter|inch|litre|hectare|acre|bag|km\b))"
)
_HOUSE_RE = re.compile(
    r"\b(?:"
    rf"(?:plot|stand|erf|farm)\s*(?:no\.?|number|num|#)?\s*\d+[A-Za-z]?\b(?:/[A-Za-z0-9]+)*{_NOT_A_COUNT}"
    r"|(?:house|hse|flat|apartment|apt|unit|h/no)\s*(?:no\.?|number|num|#)\s*\d+[A-Za-z]?"
    r"|(?:house|hse|flat|apartment|apt|unit)\s+[A-Za-z]\d{1,4}"
    r"|h/no\.?\s*\d+[A-Za-z]?"
    rf"|(?:house|hse|flat|apartment|apt|unit)\s+\d+[A-Za-z]?\b{_NOT_A_COUNT}"
    r")\b",
    re.IGNORECASE,
)
_SMALL_WORD = r"(?:on|in|the|a|of|from|along|to|at|near|and|or|for|by|with)\b"
#: ``12 Cairo Road``, ``No. 4 Great East Rd``. Drive, Lane, Way and Close need a capital letter,
#: because in lower case they are ordinary words.
_STREET_RE = re.compile(
    rf"\b\d{{1,5}}[A-Za-z]?,?\s+(?:(?!(?i:{_SMALL_WORD}))[A-Za-z][\w'’.\-]*\s+){{1,3}}"
    r"(?:(?i:road|rd|street|avenue|crescent)(?!\s+(?i:light|lamp|sign))|Ave|Close|Drive|Lane|Way)\b"
)
_ADDRESS_PATTERNS = (_HOUSE_RE, _STREET_RE)


def strip_listing_text(value: Any) -> Any:
    """A provider's public listing text (or a dict or list of it) without a phone number or link.

    A salon may say where it is, so addresses stay. Text with nothing to hide is unchanged. A dict
    or list entry that was only a number is dropped, because an empty text is not a valid entry. A
    label and value in a list belong together, so losing one drops both.
    """
    if isinstance(value, str):
        result = strip_private(value, keep_addresses=True)
        return result.clean_text if result.hit_count else value
    if isinstance(value, dict):
        # ``image`` is a stored picture's id, where digits can look like a number.
        cleaned = {
            key: item if key == "image" else strip_listing_text(item) for key, item in value.items()
        }
        return {key: item for key, item in cleaned.items() if item != "" or value[key] == ""}
    if isinstance(value, list):
        kept = []
        for item in value:
            text = strip_listing_text(item)
            emptied = text == "" and item != ""
            incomplete = isinstance(item, dict) and len(text) < len(item)
            if not emptied and not incomplete:
                kept.append(text)
        return kept
    return value


def phone_free(value: Any) -> Any:
    """A shop's name or landmark without a phone number. A web address stays: it can be a name."""
    if not isinstance(value, str):
        return value
    result = strip_private(value, keep_addresses=True)
    has_number = any(sum(map(str.isdigit, span)) >= 7 for span in result.stripped_spans)
    return result.clean_text if has_number else value


def require_phone_free(value: str, field: str) -> str:
    """A name as saved. Numbers come out; a name that is only a number is refused."""
    name = str(phone_free(value.strip()))
    if not name:
        raise AppError(
            code="validation_error",
            message="Use a name, not a phone number",
            http_status=422,
            details={"field": field},
        )
    return name


def public_shop_name(value: Any) -> str:
    """The name shown before payment, also when saved before names were cleaned."""
    return str(phone_free(value) or "") or ("—" if value else "")


def public_shop_row(row: dict[str, Any]) -> dict[str, Any]:
    """A ``vendors`` row for other people: name, description and places without a number."""
    cleaned = {**row}
    if "display_name" in row:
        cleaned["display_name"] = public_shop_name(row["display_name"])
    if "description" in row:
        cleaned["description"] = strip_listing_text(row["description"])
    places = row.get("vendor_locations")
    if isinstance(places, list):
        cleaned["vendor_locations"] = [
            {
                **place,
                **{key: phone_free(place[key]) for key in ("landmark", "address") if key in place},
            }
            if isinstance(place, dict)
            else place
            for place in places
        ]
    return cleaned


_PUBLIC_TEXT = ("title", "name", "description", "service_area", "includes", "attributes")


def public_service_row(row: dict[str, Any]) -> dict[str, Any]:
    """A service or package row for other people, also when saved before writes were cleaned."""
    return {**row, **{key: strip_listing_text(row[key]) for key in _PUBLIC_TEXT if key in row}}


_MAX_PASSES = 20
_DIGITS_RE = re.compile(rf"\d(?:{_SEP}\d){{8,}}")


def strip_private(
    text: str | None, notice: str = "", *, keep_addresses: bool = False
) -> StripResult:
    """Remove contacts and street addresses until none is left.

    ``keep_addresses`` is for a provider's own public listing: a salon may say where it is.

    One pass is not enough: taking one contact out can join the halves of another.
    """
    clean = (text or "").strip()
    patterns = (_PHONE_RE,) if keep_addresses else (_PHONE_RE, *_ADDRESS_PATTERNS)
    spans: list[str] = []
    for _ in range(_MAX_PASSES):
        result = strip_contacts(clean, notice=notice)
        clean = result.clean_text
        found = list(result.stripped_spans)
        for pattern in patterns:
            found += [match.group().strip() for match in pattern.finditer(clean)]
            clean = pattern.sub(notice, clean)
        if not found:
            return StripResult(clean_text=clean.strip(), stripped_spans=spans, hit_count=len(spans))
        spans += found
    # Digits written back to back on purpose: take out what is left at once, so this stays quick.
    spans += [match.group() for match in _DIGITS_RE.finditer(clean)]
    clean = _DIGITS_RE.sub(notice, clean).strip()
    return StripResult(clean_text=clean, stripped_spans=spans, hit_count=len(spans))
