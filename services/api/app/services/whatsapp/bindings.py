"""Admin-bound vendor numbers. A number that is not bound cannot run commands."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from app.errors import AppError
from app.services.identity import lookup_confirmed_phone
from app.services.whatsapp.phones import e164, rows
from app.services.whatsapp_consent import profile_stop_state

_TABLE = "whatsapp_vendor_numbers"


def _one(client: Any, table: str, columns: str, row_id: str) -> dict[str, Any] | None:
    found = rows(client.table(table).select(columns).eq("id", row_id).limit(1).execute())
    return found[0] if found else None


def _owner_phone(client: Any, owner_user_id: str) -> str | None:
    """The owner's number as confirmed by SMS code, never the one typed on the profile."""
    return e164(lookup_confirmed_phone(SimpleNamespace(client=client), user_id=owner_user_id))


def live_binding(client: Any, vendor_id: str) -> dict[str, Any] | None:
    found = rows(
        client.table(_TABLE)
        .select("id, vendor_id, phone, bound_at")
        .eq("vendor_id", vendor_id)
        .is_("revoked_at", "null")
        .limit(1)
        .execute()
    )
    return found[0] if found else None


def resolve_bound_vendor(
    client: Any, phone: str, *, require_opt_in: bool = False
) -> dict[str, str] | None:
    """Return ``{vendor_id, owner_user_id}`` for a bound sender, else None.

    All of these must hold: one live binding for the number, the shop is active
    with KYC tier 1 or more, and the owner's verified phone is still that number.
    """
    number = e164(phone)
    if number is None:
        return None
    bound = rows(
        client.table(_TABLE)
        .select("vendor_id")
        .eq("phone", number)
        .is_("revoked_at", "null")
        .limit(2)
        .execute()
    )
    if len(bound) != 1 or not bound[0].get("vendor_id"):
        return None
    vendor_id = str(bound[0]["vendor_id"])
    vendor = _one(client, "vendors", "id, owner_user_id, status, kyc_tier", vendor_id)
    if vendor is None or str(vendor.get("status") or "") != "active":
        return None
    try:
        tier = int(vendor.get("kyc_tier") or 0)
    except (TypeError, ValueError):
        return None
    owner_id = str(vendor.get("owner_user_id") or "")
    if tier < 1 or not owner_id:
        return None
    profile = _one(
        client, "profiles", "phone, notif_prefs, whatsapp_stop_at, whatsapp_opt_in_at", owner_id
    )
    # The profile is read for STOP and opt-in only; the number itself must be the one confirmed
    # by SMS code, not the one typed on the profile.
    if not profile or number != _owner_phone(client, owner_id):
        return None
    # The webhook can still save an opt-out when the marker write fails.
    prefs = profile.get("notif_prefs")
    if isinstance(prefs, dict) and prefs.get("whatsapp") is False:
        return None
    if require_opt_in and (
        not profile.get("whatsapp_opt_in_at")
        or not isinstance(prefs, dict)
        or prefs.get("whatsapp") is not True
    ):
        return None
    if profile_stop_state(profile) != "clear":
        return None
    return {"vendor_id": vendor_id, "owner_user_id": owner_id}


def revoke_number(client: Any, vendor_id: str, *, reason: str) -> int:
    """Revoke the shop's live binding and drop unconfirmed actions."""
    revoked = rows(
        client.table(_TABLE)
        .update({"revoked_at": datetime.now(UTC).isoformat(), "revoked_reason": reason})
        .eq("vendor_id", vendor_id)
        .is_("revoked_at", "null")
        .execute()
    )
    client.table("whatsapp_pending_actions").delete().eq("vendor_id", vendor_id).execute()
    return len(revoked)


def bind_number(client: Any, *, vendor_id: str, phone: str, admin_id: str) -> dict[str, Any]:
    """Bind the owner's verified phone to the shop, replacing any earlier binding."""
    vendor = _one(client, "vendors", "id, owner_user_id", vendor_id)
    if vendor is None:
        raise AppError(code="not_found", message="Vendor not found", http_status=404)
    number = e164(phone)
    if number is None or number != _owner_phone(client, str(vendor.get("owner_user_id") or "")):
        raise AppError(
            code="whatsapp_number_mismatch",
            message="The number must be the shop owner's verified phone",
            http_status=422,
        )
    holder = rows(
        client.table(_TABLE)
        .select("vendor_id")
        .eq("phone", number)
        .is_("revoked_at", "null")
        .limit(1)
        .execute()
    )
    if holder and str(holder[0].get("vendor_id")) != vendor_id:
        raise AppError(
            code="whatsapp_number_taken",
            message="This number is bound to another shop",
            http_status=409,
        )
    revoke_number(client, vendor_id, reason="replaced")
    created = rows(
        client.table(_TABLE)
        .insert({"vendor_id": vendor_id, "phone": number, "bound_by": admin_id})
        .execute()
    )
    if not created:
        raise AppError(
            code="whatsapp_bind_failed", message="Could not bind the number", http_status=500
        )
    return created[0]
