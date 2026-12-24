"""Who may see a customer's full phone number in admin answers.

Only admins who need to contact the customer (``logistics.manage`` or ``finance.operate``)
get the full number. Everyone else sees the last four digits. Masking happens here, in the
API, so a changed page cannot leak the number. Searching by a full number is unaffected:
the search runs on the server against the stored number and only the answer is masked.
"""

from __future__ import annotations

from typing import Any

from app.core.auth import CurrentUser, load_admin_permissions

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
