"""Hold a change until the vendor replies ``YES <code>``.

The caller creates a pending action, sends the code, and runs the action only
when ``take_pending`` returns it. It returns a row once, and the caller must
re-check flags and ownership before acting.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.whatsapp.phones import e164, rows

logger = logging.getLogger(__name__)

CONFIRM_TTL = timedelta(minutes=5)
# How long a used code is still recognised. Longer than the code's life plus the
# stale-message guard, so a late second YES is never called wrong.
USED_MEMORY = timedelta(minutes=15)
_TABLE = "whatsapp_pending_actions"
_REPLY = re.compile(r"^\s*yes[\s:]+(\d{4})\s*$", re.IGNORECASE)


def parse_confirmation(text: str) -> str | None:
    match = _REPLY.match(text or "")
    return match.group(1) if match else None


def create_pending(
    client: Any,
    *,
    vendor_id: str,
    phone: str,
    action: str,
    params: dict[str, Any],
    inbound_message_id: str | None,
    now: datetime | None = None,
) -> str | None:
    """Store the action and return its code. None means send nothing.

    A repeated delivery of the same message returns None. A new request replaces
    the sender's earlier unconfirmed one. Two requests arriving at the same moment
    can leave two live codes; each still runs only its own action, once.
    """
    number = e164(phone)
    if number is None or not inbound_message_id:
        return None
    seen = rows(
        client.table(_TABLE)
        .select("id")
        .eq("source_message_id", inbound_message_id)
        .limit(1)
        .execute()
    )
    if seen:
        return None
    moment = now or datetime.now(UTC)
    (
        client.table(_TABLE)
        # expires_at moves too: that is how a replaced code differs from a used one.
        .update({"consumed_at": moment.isoformat(), "expires_at": moment.isoformat()})
        .eq("vendor_id", vendor_id)
        .eq("phone", number)
        .is_("consumed_at", "null")
        .execute()
    )
    code = f"{secrets.randbelow(10_000):04d}"
    try:
        client.table(_TABLE).insert(
            {
                "vendor_id": vendor_id,
                "phone": number,
                "source_message_id": inbound_message_id,
                "code": code,
                "action": action,
                "params": params,
                "expires_at": (moment + CONFIRM_TTL).isoformat(),
            }
        ).execute()
    except Exception as exc:
        # The full error can quote the row: phone, code and message id.
        logger.warning(
            "whatsapp.pending_action_insert_failed", extra={"error_type": type(exc).__name__}
        )
        return None
    return code


def take_pending(
    client: Any,
    *,
    vendor_id: str,
    phone: str,
    code: str,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Consume the live action for this code. Wrong, expired or used gives None."""
    number = e164(phone)
    if number is None:
        return None
    moment = (now or datetime.now(UTC)).isoformat()
    taken = rows(
        client.table(_TABLE)
        .update({"consumed_at": moment})
        .eq("vendor_id", vendor_id)
        .eq("phone", number)
        .eq("code", code)
        .is_("consumed_at", "null")
        .gt("expires_at", moment)
        .execute()
    )
    return taken[0] if len(taken) == 1 else None


def find_used(
    client: Any,
    *,
    vendor_id: str,
    phone: str,
    code: str,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """The recently confirmed action for this code, so a second YES is not "wrong"."""
    number = e164(phone)
    if number is None:
        return None
    since = (now or datetime.now(UTC)) - USED_MEMORY
    found = rows(
        client.table(_TABLE)
        .select("*")
        .eq("vendor_id", vendor_id)
        .eq("phone", number)
        .eq("code", code)
        .gt("consumed_at", since.isoformat())
        .execute()
    )
    for row in found:
        used_at = datetime.fromisoformat(str(row["consumed_at"]))
        # take_pending consumes before expiry; a replaced code has both equal.
        if datetime.fromisoformat(str(row["expires_at"])) > used_at:
            return row
    return None


def record_result(client: Any, *, pending: dict[str, Any], result: str) -> None:
    """Keep the answer, so a second YES can repeat it. Never fails the action."""
    params = pending.get("params")
    kept = {**(params if isinstance(params, dict) else {}), "result": result}
    try:
        client.table(_TABLE).update({"params": kept}).eq("id", pending.get("id")).execute()
    except Exception as exc:
        logger.warning(
            "whatsapp.pending_result_not_saved", extra={"error_type": type(exc).__name__}
        )
