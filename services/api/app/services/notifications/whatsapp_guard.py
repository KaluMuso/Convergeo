"""Fail-closed production guard for WhatsApp Cloud API sends.

Credentials alone must never put real users on WhatsApp. Two env switches, both
default closed:

* ``WHATSAPP_SEND_ENABLED=true``: master kill switch. Unset/anything else = no sends.
* ``WHATSAPP_PROD_ALLOWLIST``: comma-separated E.164 numbers that may receive messages.
  Unset/empty = nobody. ``*`` (explicit) = everyone, for the general launch.

A blocked send is a permanent WhatsApp failure, so the existing fallback sends the
same message by SMS/email. Phone numbers are never logged in full.
"""

from __future__ import annotations

import os
import re

SEND_ENABLED_ENV = "WHATSAPP_SEND_ENABLED"
ALLOWLIST_ENV = "WHATSAPP_PROD_ALLOWLIST"
ALLOW_ALL = "*"


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def whatsapp_send_enabled() -> bool:
    return os.environ.get(SEND_ENABLED_ENV, "").strip().lower() == "true"


def _allowlist() -> frozenset[str]:
    raw = os.environ.get(ALLOWLIST_ENV, "")
    return frozenset(item.strip() for item in raw.split(",") if item.strip())


def whatsapp_recipient_allowed(to_e164: str) -> bool:
    """True only when sends are enabled and the number is allowlisted (or ``*``)."""
    if not whatsapp_send_enabled():
        return False
    allowed = _allowlist()
    if ALLOW_ALL in allowed:
        return True
    target = _digits(to_e164)
    if not target:
        return False
    return any(_digits(item) == target for item in allowed if item != ALLOW_ALL)


def mask_recipient(to_e164: str) -> str:
    digits = _digits(to_e164)
    return f"***{digits[-4:]}" if len(digits) >= 4 else "****"
