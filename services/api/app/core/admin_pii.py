"""Who may see a customer's full phone number in admin answers.

Only admins who need to contact the customer (``logistics.manage`` or ``finance.operate``)
get the full number. Everyone else sees the last four digits. Masking happens here, in the
API, so a changed page cannot leak the number. Searching by a full number is unaffected:
the search runs on the server against the stored number and only the answer is masked.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.auth import CurrentUser, load_admin_permissions

_PHONE_TEXT_RE = re.compile(r"[0-9+\-() ]+")

#: Same set that may press "Confirmed by phone" on a cash order.
CONTACT_PHONE_PERMISSIONS = frozenset({"logistics.manage", "finance.operate"})


def can_view_full_phone(user: CurrentUser, service_client: Any) -> bool:
    return bool(CONTACT_PHONE_PERMISSIONS & load_admin_permissions(user, service_client))


def mask_phone_last4(phone: str | None) -> str | None:
    """``+260971234567`` becomes ``••••4567``; empty values stay as they are."""
    if not phone or not phone.strip():
        return phone
    digits = phone.strip()
    return "••••" + digits[-4:] if len(digits) > 4 else "••••"


def phone_for_admin(phone: str | None, *, full: bool) -> str | None:
    return phone if full else mask_phone_last4(phone)


def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def normalise_zm_phone(raw: str) -> str | None:
    """A complete Zambian number in any normal format as ``+260XXXXXXXXX``, else None.

    Accepts ``09XXXXXXXX``, ``9XXXXXXXX``, ``260XXXXXXXXX`` and ``+260XXXXXXXXX``.
    """
    digits = _digits(raw)
    if len(digits) == 12 and digits.startswith("260"):
        return "+" + digits
    if len(digits) == 10 and digits.startswith("0"):
        return "+260" + digits[1:]
    if len(digits) == 9 and digits[0] in "79":
        return "+260" + digits
    return None


def phone_ilike_pattern(raw: str, *, full: bool) -> str | None:
    """The ``ilike`` pattern a phone search may use, or None when it may match nothing.

    Admins who may contact the customer keep partial search. Admins who see four digits can
    only search by the complete number (any normal format) or by exactly the last four, so
    the hidden digits cannot be rebuilt one guess at a time.
    """
    cleaned = raw.strip()
    digits = _digits(cleaned)
    # Only text that looks like a phone number searches the phone field: "Shop 24" or an
    # order id must not match customers whose number happens to contain those digits.
    if not digits or not _PHONE_TEXT_RE.fullmatch(cleaned):
        return None
    if full:
        # Numbers are stored as +260…, so a number typed as 097… must lose its first 0.
        if digits[0] == "0" and digits[1:2] in {"5", "7", "9"}:
            digits = "260" + digits[1:]
        return f"%{digits}%"
    complete = normalise_zm_phone(cleaned)
    if complete is not None:
        return f"%{complete[1:]}"  # suffix match: tolerates a stored number without the "+"
    if len(digits) == 4 and digits == cleaned.replace(" ", ""):
        return f"%{digits}"
    return None


def phone_matches(stored: str | None, raw: str, *, full: bool) -> bool:
    """Same rule as ``phone_ilike_pattern`` for rows already in memory (dispute queue)."""
    if not stored:
        return False
    pattern = phone_ilike_pattern(raw, full=full)
    if pattern is None:
        return False
    stored_digits = _digits(stored)
    if pattern.endswith("%"):
        return pattern.strip("%") in stored_digits
    return stored_digits.endswith(pattern.lstrip("%"))
