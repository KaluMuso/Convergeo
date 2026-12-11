"""Public classified payloads — never expose seller phone or contact table fields."""

from __future__ import annotations

import re
from typing import Any

from app.services.classifieds.schemas import PUBLIC_LISTING_FIELDS

_PHONE_KEY_RE = re.compile(r"phone", re.IGNORECASE)
_E164_RE = re.compile(r"\+[1-9]\d{7,14}")


def public_listing_row(row: dict[str, Any]) -> dict[str, Any]:
    out = {key: row[key] for key in PUBLIC_LISTING_FIELDS if key in row}
    return scrub_phones_from_value(out)


def scrub_phones_from_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: scrub_phones_from_value(v)
            for k, v in value.items()
            if not _PHONE_KEY_RE.search(k)
        }
    if isinstance(value, list):
        return [scrub_phones_from_value(v) for v in value]
    if isinstance(value, str) and _E164_RE.search(value):
        return _E164_RE.sub("[redacted]", value)
    return value


def assert_public_json_has_no_phone(payload: Any) -> None:
    text = str(payload)
    if _E164_RE.search(text):
        msg = "public classified payload leaked E.164 phone"
        raise AssertionError(msg)
    if _PHONE_KEY_RE.search(text) and "phone_revealed" not in text:
        lowered = text.lower()
        if "seller_phone" in lowered or "phone_e164" in lowered:
            msg = "public classified payload contains phone field"
            raise AssertionError(msg)