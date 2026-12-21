"""Resolve a WhatsApp sender to one active vendor owner.

The public storefront number (``vendors.whatsapp_msisdn``) is never used.
The sender must be the vendor owner's profile phone, the vendor must be
active with KYC tier at least 1, and the number must already be on the
production allowlist. Two matches fail closed.
"""

from __future__ import annotations

import re
from typing import Any

_DIGITS = re.compile(r"\D")


def phone_digits(value: str) -> str:
    return _DIGITS.sub("", value or "")


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def resolve_vendor_owner(client: Any, phone: str) -> dict[str, str] | None:
    """Return ``{vendor_id, owner_user_id}`` or None."""
    digits = phone_digits(phone)
    if len(digits) < 11:
        return None
    profiles: list[dict[str, Any]] = []
    for candidate in (f"+{digits}", digits):
        response = (
            client.table("profiles").select("id, phone").eq("phone", candidate).limit(2).execute()
        )
        profiles = _rows(response)
        if profiles:
            break
    if len(profiles) != 1 or not profiles[0].get("id"):
        return None
    owner_id = str(profiles[0]["id"])
    vendors = _rows(
        client.table("vendors")
        .select("id, owner_user_id, status, kyc_tier")
        .eq("owner_user_id", owner_id)
        .limit(2)
        .execute()
    )
    if len(vendors) != 1:
        return None
    vendor = vendors[0]
    if str(vendor.get("status") or "") != "active":
        return None
    try:
        tier = int(vendor.get("kyc_tier") or 0)
    except (TypeError, ValueError):
        return None
    if tier < 1 or not vendor.get("id"):
        return None
    return {"vendor_id": str(vendor["id"]), "owner_user_id": owner_id}
