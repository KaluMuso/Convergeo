"""WhatsApp consent ledger: STOP/START events keyed by Meta's own message time.

Every STOP/START the webhook receives is written to ``whatsapp_inbound_messages`` as a
``consent_stop`` / ``consent_start`` row whose ``received_at`` is the time the person sent
it (Meta's ``timestamp``), not the time we processed it. That gives three guarantees:

* the unique ``wa_message_id`` makes a redelivered message a no-op (replay guard);
* a START only applies when no STOP at the same time or later exists (STOP wins), so an old
  START replayed after a newer STOP cannot re-subscribe anyone;
* any read or write error means "cannot prove it is safe", so START is ignored (fail closed).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Literal

from postgrest.exceptions import APIError

logger = logging.getLogger(__name__)

TABLE = "whatsapp_inbound_messages"
TYPE_STOP = "consent_stop"
TYPE_START = "consent_start"
_UNIQUE_VIOLATION = "23505"

RecordResult = Literal["recorded", "duplicate", "unavailable"]


def meta_timestamp_iso(message_timestamp: str | None) -> str | None:
    """Meta's epoch-seconds string as an ISO UTC time, or None when unusable."""
    try:
        return datetime.fromtimestamp(int(str(message_timestamp)), tz=UTC).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def record_consent_event(
    client: Any,
    *,
    wa_message_id: str,
    from_phone: str,
    profile_id: str,
    kind: Literal["stop", "start"],
    keyword: str,
    occurred_at_iso: str,
) -> RecordResult:
    now = datetime.now(UTC).isoformat()
    row = {
        "wa_message_id": wa_message_id,
        "from_phone": from_phone,
        "profile_id": profile_id,
        "message_type": TYPE_STOP if kind == "stop" else TYPE_START,
        "body": keyword[:50],
        "intent": "other",
        "status": "resolved",
        "received_at": occurred_at_iso,
        "resolved_at": now,
    }
    try:
        response = client.table(TABLE).insert(row).execute()
    except APIError as exc:
        if getattr(exc, "code", None) == _UNIQUE_VIOLATION:
            return "duplicate"
        logger.warning("whatsapp consent event insert failed", exc_info=True)
        return "unavailable"
    except Exception:
        logger.warning("whatsapp consent event insert failed", exc_info=True)
        return "unavailable"
    data = getattr(response, "data", None)
    return "recorded" if data else "duplicate"


def stop_at_or_after(client: Any, *, profile_id: str, occurred_at_iso: str) -> bool:
    """True if a STOP exists at or after ``occurred_at_iso`` (or we cannot tell)."""
    try:
        response = (
            client.table(TABLE)
            .select("id")
            .eq("profile_id", profile_id)
            .eq("message_type", TYPE_STOP)
            .gte("received_at", occurred_at_iso)
            .limit(1)
            .execute()
        )
    except Exception:
        logger.warning("whatsapp consent lookup failed; treating as blocked", exc_info=True)
        return True
    data = getattr(response, "data", None)
    return not isinstance(data, list) or len(data) > 0


def release_consent_event(client: Any, *, wa_message_id: str) -> None:
    """Best-effort undo of a recorded event so Meta's retry can be processed again."""
    try:
        client.table(TABLE).delete().eq("wa_message_id", wa_message_id).execute()
    except Exception:
        logger.warning(
            "failed to release whatsapp consent event",
            exc_info=True,
            extra={"wa_message_id": wa_message_id},
        )
