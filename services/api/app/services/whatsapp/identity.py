"""Resolve a WhatsApp sender to one active vendor owner.

The public storefront number (``vendors.whatsapp_msisdn``) is never used.
An admin must have bound the sender's number to the shop: see ``bindings``.
Replies also need the number on the production allowlist.
"""

from __future__ import annotations

import re
from typing import Any

from app.services.whatsapp.bindings import resolve_bound_vendor

_DIGITS = re.compile(r"\D")


def phone_digits(value: str) -> str:
    return _DIGITS.sub("", value or "")


def resolve_vendor_owner(client: Any, phone: str) -> dict[str, str] | None:
    """Return ``{vendor_id, owner_user_id}`` or None."""
    return resolve_bound_vendor(client, phone)
