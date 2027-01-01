"""WhatsApp consent ledger: STOP/START events keyed by Meta's own message time.

Every STOP/START the webhook receives is written to ``whatsapp_inbound_messages`` as a
``consent_stop`` / ``consent_start`` row whose ``received_at`` is the time the person sent
it (Meta's ``timestamp``), not the time we processed it. That gives three guarantees:

* the unique ``wa_message_id`` makes a redelivered message a no-op (replay guard);
* a START only applies when no STOP at the same time or later exists (STOP wins), so an old
  START replayed after a newer STOP cannot re-subscribe anyone;
* any read or write error means "cannot prove it is safe", so START is ignored (fail closed).

The ledger alone is not enough: if a STOP's ledger insert fails, the opt-out is already in
force but an older START could still pass the ledger check before Meta redelivers the STOP.
So the STOP decision and its ordering time are also written to the profile row
(``profiles.whatsapp_stop_at``) in the SAME update that switches WhatsApp off. That
single write is the atomic record; START checks it as well as the ledger.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Literal

from app.logging import error_fields
from postgrest.exceptions import APIError

logger = logging.getLogger(__name__)

TABLE = "whatsapp_inbound_messages"
TYPE_STOP = "consent_stop"
TYPE_START = "consent_start"
_UNIQUE_VIOLATION = "23505"

RecordResult = Literal["recorded", "duplicate", "unavailable"]

PROFILES_TABLE = "profiles"
STOP_MARKER_COLUMN = "whatsapp_stop_at"


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def read_stop_marker(client: Any, *, profile_id: str) -> tuple[bool, datetime | None]:
    """(readable, time of the latest STOP stored on the profile row)."""
    try:
        response = (
            client.table(PROFILES_TABLE)
            .select(STOP_MARKER_COLUMN)
            .eq("id", profile_id)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning("whatsapp stop marker read failed", extra=error_fields())
        return False, None
    row = getattr(response, "data", None)
    if not isinstance(row, dict):
        return False, None
    raw = row.get(STOP_MARKER_COLUMN)
    if raw is None:
        return True, None
    parsed = _parse_iso(raw)
    return (parsed is not None), parsed


StopState = Literal["clear", "stopped", "unreadable"]


def stop_state(client: Any, *, profile_id: str) -> StopState:
    """ "stopped" while the person's latest STOP is in force, "clear" when it is not, and
    "unreadable" when the profile could not be read (a sender should retry, never send).

    A STOP is in force while the profile holds a STOP time and no later START has set a newer
    opt-in. A STOP time that cannot be parsed counts as stopped.
    """
    try:
        response = (
            client.table(PROFILES_TABLE)
            .select(f"{STOP_MARKER_COLUMN},whatsapp_opt_in_at")
            .eq("id", profile_id)
            .maybe_single()
            .execute()
        )
    except Exception:
        logger.warning("whatsapp stop check failed", extra=error_fields())
        return "unreadable"
    row = getattr(response, "data", None)
    if isinstance(row, list) and len(row) == 1:
        row = row[0]
    if not isinstance(row, dict):
        return "unreadable"
    return profile_stop_state(row)


def profile_stop_state(row: dict[str, Any]) -> StopState:
    """Evaluate a profile selected with both STOP and opt-in timestamps."""
    raw_stop = row.get(STOP_MARKER_COLUMN)
    if raw_stop is None:
        return "clear"
    stop_at = _parse_iso(raw_stop)
    if stop_at is None:
        return "stopped"
    opt_in_at = _parse_iso(row.get("whatsapp_opt_in_at"))
    return "stopped" if (opt_in_at is None or opt_in_at < stop_at) else "clear"


def has_active_stop(client: Any, *, profile_id: str) -> bool:
    """True when the person's latest STOP is still in force (or we cannot tell).

    Anything unreadable counts as stopped: no automatic reply is better than one after a STOP.
    """
    return stop_state(client, profile_id=profile_id) != "clear"


def stop_marker_older_filter(stop_at_iso: str) -> str:
    """PostgREST ``or`` filter: the stored STOP time is missing or strictly older than ours."""
    return f"{STOP_MARKER_COLUMN}.is.null,{STOP_MARKER_COLUMN}.lt.{stop_at_iso}"


def profile_stop_at_or_after(client: Any, *, profile_id: str, occurred_at_iso: str) -> bool:
    """True if the profile row records a STOP at or after the time (or we cannot tell)."""
    readable, stored = read_stop_marker(client, profile_id=profile_id)
    if not readable:
        return True
    if stored is None:
        return False
    ours = _parse_iso(occurred_at_iso)
    return ours is None or stored >= ours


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
        # Never exc_info: an APIError can quote the failing row (phone, wamid).
        logger.warning("whatsapp consent event insert failed", extra=error_fields())
        return "unavailable"
    except Exception:
        logger.warning("whatsapp consent event insert failed", extra=error_fields())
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
        logger.warning("whatsapp consent lookup failed; treating as blocked", extra=error_fields())
        return True
    data = getattr(response, "data", None)
    return not isinstance(data, list) or len(data) > 0


def release_consent_event(client: Any, *, wa_message_id: str) -> None:
    """Best-effort undo of a recorded event so Meta's retry can be processed again."""
    try:
        client.table(TABLE).delete().eq("wa_message_id", wa_message_id).execute()
    except Exception:
        # Imported here: the notifications package imports this module, so a top-level import
        # would loop when this module is the first one loaded.
        from app.services.notifications.dedupe import log_hash

        # A wamid encodes the sender's phone: log only a hash of it, never the error text.
        logger.warning(
            "failed to release whatsapp consent event",
            extra={**error_fields(), "dedupe_entity_hash": log_hash(wa_message_id)},
        )
