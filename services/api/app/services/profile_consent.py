"""Guarded read-modify-write of the profile fields that carry WhatsApp consent.

``profiles.notif_prefs``, ``profiles.whatsapp_opt_in_at`` and ``profiles.phone`` have to move
together: a consent timestamp is only meaningful for the phone it was recorded against. Every
writer of these columns (phone change at checkout, the preferences screen, onboarding) goes
through :func:`update_profile_if_unchanged`, which writes only if the row is still the one that
was read (``updated_at`` rotates on every profile write). A concurrent change makes the write
match no row; the writer then re-reads and rebuilds its update from the new state, so a stale
preference save can never put a consent back onto a number that has just been replaced.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.errors import AppError

PROFILE_CONSENT_COLUMNS = "phone, notif_prefs, whatsapp_opt_in_at, updated_at"
MAX_WRITE_ATTEMPTS = 5


def whatsapp_consent_reset(raw_prefs: object) -> dict[str, Any]:
    """Update fragment that withdraws WhatsApp consent (preference and timestamp together)."""
    prefs = dict(raw_prefs) if isinstance(raw_prefs, dict) else {}
    prefs["whatsapp"] = False
    return {"notif_prefs": prefs, "whatsapp_opt_in_at": None}


def update_profile_if_unchanged(
    client: Any,
    user_id: str,
    build: Callable[[dict[str, Any]], dict[str, Any] | None],
) -> dict[str, Any] | None:
    """Read the profile, let ``build`` derive an update, write it only if nothing changed.

    ``build`` receives the freshly read row and returns the columns to write, or ``None`` for no
    write. Returns the row as stored after the call, or ``None`` when the profile does not exist.
    """
    for _ in range(MAX_WRITE_ATTEMPTS):
        response = (
            client.table("profiles")
            .select(PROFILE_CONSENT_COLUMNS)
            .eq("id", user_id)
            .is_("deleted_at", "null")
            .maybe_single()
            .execute()
        )
        row = getattr(response, "data", None)
        if not isinstance(row, dict):
            return None
        updates = build(row)
        if not updates:
            return row
        # Live profiles only: the service-role client bypasses the owner policies that
        # hide a soft-deleted account, so the predicate is repeated here.
        query = client.table("profiles").update(updates).eq("id", user_id).is_("deleted_at", "null")
        stamp = row.get("updated_at")
        if stamp:
            query = query.eq("updated_at", stamp)
        written = getattr(query.execute(), "data", None)
        if isinstance(written, list) and not written:
            continue  # the row changed after it was read: rebuild from the new state
        return {**row, **updates}
    raise AppError(
        code="account.profile_busy",
        message="Your profile was changed while saving. Please try again.",
        http_status=409,
    )
