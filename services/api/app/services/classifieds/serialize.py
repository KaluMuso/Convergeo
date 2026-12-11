"""Public classified payloads — never expose seller phone or vendor ids."""

from __future__ import annotations

import json
import re
from typing import Any

from app.services.classifieds.phone_scrub import scrub_classified_text
from app.services.classifieds.schemas import PUBLIC_LISTING_FIELDS

_PHONE_KEY_RE = re.compile(r"phone", re.IGNORECASE)
_VENDOR_ID_RE = re.compile(r"vendor_id", re.IGNORECASE)
_DIGIT_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\+?26\s*0|0)(?:[\s._/\-]*\d){8,14}(?![A-Za-z0-9])"
)
_E164_RE = re.compile(r"\+[1-9]\d{7,14}")


def _blur_private_home_coords(row: dict[str, Any]) -> dict[str, Any]:
    details = row.get("details")
    if not isinstance(details, dict) or not details.get("private_home"):
        return row
    out = dict(row)
    for key in ("lat", "lng"):
        val = out.get(key)
        if isinstance(val, (int, float)):
            out[key] = round(float(val), 2)
    return out


def public_listing_row(row: dict[str, Any], *, seller_handle: str | None = None) -> dict[str, Any]:
    scrubbed = _blur_private_home_coords(row)
    for key in ("title", "description", "landmark"):
        if isinstance(scrubbed.get(key), str):
            scrubbed[key] = scrub_classified_text(str(scrubbed[key]))
    out: dict[str, Any] = {key: scrubbed[key] for key in PUBLIC_LISTING_FIELDS if key in scrubbed}
    out["seller_handle"] = seller_handle or scrubbed.get("seller_handle") or "seller"
    return scrub_phones_from_value(out)


def scrub_phones_from_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: scrub_phones_from_value(v)
            for k, v in value.items()
            if not _PHONE_KEY_RE.search(k) and not _VENDOR_ID_RE.search(k)
        }
    if isinstance(value, list):
        return [scrub_phones_from_value(v) for v in value]
    if isinstance(value, str):
        return _E164_RE.sub("[redacted]", _DIGIT_PHONE_RE.sub("[redacted]", value))
    return value


def assert_public_json_has_no_phone_or_vendor_id(payload: Any) -> None:
    text = json.dumps(payload, default=str)
    if _E164_RE.search(text) or _DIGIT_PHONE_RE.search(text):
        raise AssertionError("public classified payload leaked phone-shaped digits")
    if "vendor_id" in text.lower():
        raise AssertionError("public classified payload contains vendor_id")
    if any(tok in text.lower() for tok in ("seller_phone", "phone_e164", "whatsapp_msisdn")):
        raise AssertionError("public classified payload contains phone field")


def assert_public_json_has_no_phone(payload: Any) -> None:
    assert_public_json_has_no_phone_or_vendor_id(payload)