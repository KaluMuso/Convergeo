"""Front door of the WhatsApp menu engine (flag ``whatsapp_engine``, default off).

The webhook has already checked Meta's signature and applied STOP and START. Every other
message then passes here, in this order: flag, replay check, per-number limit, age check,
who is writing, route. Whatever the engine does not handle continues to the lanes that were
there before it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Any

from app.core.ratelimit import bump_rate_counter
from app.services.notifications.whatsapp_guard import mask_recipient
from app.services.whatsapp.flags import WHATSAPP_ENGINE, flag_enabled
from app.services.whatsapp.guard import is_stale
from app.services.whatsapp.personas import Sender, identify
from app.services.whatsapp.phones import e164, rows
from postgrest.exceptions import APIError

logger = logging.getLogger(__name__)

# (scope, window, most messages in that window)
LIMITS = (
    ("whatsapp_engine_minute", timedelta(minutes=1), 30),
    ("whatsapp_engine_day", timedelta(days=1), 200),
)


_FUNCTION_NOT_FOUND = "PGRST202"


class Verdict(Enum):
    HANDLED = "handled"  # finished, including a repeat or a dropped message
    PASS = "pass"  # not ours: the earlier lanes continue as before
    STORE = "store"  # keep it for a person, but no automatic reply and no action


@dataclass(frozen=True)
class Inbound:
    """One new, fresh message inside the limits."""

    client: Any
    phone: str
    message_id: str
    event_id: str
    text: str
    # Id of the button or list row that was tapped.
    choice: str | None
    session_id: str
    sender: Sender


Route = Callable[[Inbound], bool]


def _no_menus(_inbound: Inbound) -> bool:
    """Menus register here in a later change. Until then nothing is ours."""
    return False


def message_hash(message_id: str) -> str:
    """Meta's id encodes the phone number, so only its hash is stored."""
    return hashlib.sha256(message_id.encode("utf-8")).hexdigest()


def _node(message: dict[str, Any], *path: str) -> str | None:
    value: Any = message
    for part in path:
        value = value.get(part) if isinstance(value, dict) else None
    return value if isinstance(value, str) else None


def read_choice(message: dict[str, Any]) -> str | None:
    """The id of a tapped reply button, list row or template button."""
    return (
        _node(message, "interactive", "button_reply", "id")
        or _node(message, "interactive", "list_reply", "id")
        or _node(message, "button", "payload")
    )


def _sent_at(message: dict[str, Any]) -> str | None:
    try:
        return datetime.fromtimestamp(int(str(message.get("timestamp"))), tz=UTC).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _over_limit(client: Any, phone: str) -> bool:
    for scope, window, limit in LIMITS:
        allowed, _retry = bump_rate_counter(
            scope=scope, key=phone, window=window, limit=limit, client=client
        )
        if not allowed:
            return True
    return False


def _finish(client: Any, event_id: str, outcome: str, sender: Sender | None = None) -> None:
    changes = {"outcome": outcome, "finished_at": datetime.now(UTC).isoformat()}
    if sender is not None and sender.role is not None:
        changes["persona"] = sender.role.persona
    try:
        client.table("wa_events").update(changes).eq("id", event_id).execute()
    except Exception as exc:
        logger.warning("whatsapp.engine_event_not_finished error_type=%s", type(exc).__name__)


def _for_earlier_lanes(message: dict[str, Any]) -> Verdict:
    """Not ours. An old message still triggers nothing, whichever lane it goes to."""
    return Verdict.STORE if is_stale(message) else Verdict.PASS


def _repeat(client: Any, hashed: str, message: dict[str, Any]) -> Verdict:
    """Meta delivered a message again: never act on it twice, and never lose it.

    A repeat does not count towards the limits, so a retry is never dropped for being late.
    """
    try:
        found = rows(
            client.table("wa_events")
            .select("outcome")
            .eq("message_hash", hashed)
            .limit(1)
            .execute()
        )
    except Exception as exc:
        logger.warning("whatsapp.engine_repeat_unknown error_type=%s", type(exc).__name__)
        return Verdict.STORE
    outcome = found[0].get("outcome") if found else None
    if outcome == Verdict.HANDLED.value:
        return Verdict.HANDLED
    if outcome == Verdict.PASS.value:
        # The earlier lanes have their own replay checks, and may not have run the first time.
        return _for_earlier_lanes(message)
    # Unfinished, failed or stored: it may be half done, so a person sees it.
    return Verdict.STORE


def handle_engine_message(
    client: Any, *, phone: str, message: dict[str, Any], route: Route = _no_menus
) -> Verdict:
    """Decide what happens to one inbound message. Never raises into the webhook."""
    if not flag_enabled(client, WHATSAPP_ENGINE):
        return Verdict.PASS
    number = e164(phone)
    message_id = message.get("id")
    if number is None or not isinstance(message_id, str) or not message_id:
        return Verdict.PASS

    hashed = message_hash(message_id)
    try:
        opened = client.rpc(
            "wa_open_event",
            {
                "p_message_hash": hashed,
                "p_phone": number,
                "p_message_type": str(message.get("type") or "unknown"),
                "p_sent_at": _sent_at(message),
            },
        ).execute()
        event = opened.data if isinstance(opened.data, dict) else {}
        event_id = None if event.get("new") is False else str(event["event_id"])
    except Exception as exc:
        # Type only: a database error can quote the whole row, phone number included.
        logger.warning("whatsapp.engine_not_opened error_type=%s", type(exc).__name__)
        # This may be a repeat of something already done, so nobody acts on it again.
        return Verdict.STORE
    if event_id is None:
        return _repeat(client, hashed, message)

    try:
        dropped = _over_limit(client, number)
    except Exception as exc:
        logger.warning("whatsapp.engine_limit_unknown error_type=%s", type(exc).__name__)
        verdict = _for_earlier_lanes(message)
        _finish(client, event_id, verdict.value)
        return verdict
    if dropped:
        logger.warning("whatsapp.engine_message_dropped over_limit to=%s", mask_recipient(number))
        _finish(client, event_id, Verdict.HANDLED.value)
        return Verdict.HANDLED

    try:
        if is_stale(message):
            _finish(client, event_id, Verdict.STORE.value)
            return Verdict.STORE
        session_id = str(event["session_id"])
        sender = identify(client, phone=number, session_id=session_id)
        if sender is None:
            _finish(client, event_id, Verdict.PASS.value)
            return Verdict.PASS
        handled = route(
            Inbound(
                client=client,
                phone=number,
                message_id=message_id,
                event_id=event_id,
                text=(_node(message, "text", "body") or "").strip(),
                choice=read_choice(message),
                session_id=session_id,
                sender=sender,
            )
        )
    except Exception as exc:
        logger.warning("whatsapp.engine_failed error_type=%s", type(exc).__name__)
        # A handler may have done part of its work, so no other lane may act on this message.
        _finish(client, event_id, "error")
        return Verdict.STORE
    verdict = Verdict.HANDLED if handled else Verdict.PASS
    _finish(client, event_id, verdict.value, sender)
    return verdict


def purge_engine_rows(client: Any) -> int:
    """Daily tidy-up of old engine rows. 0 when the database does not have the engine yet."""
    try:
        counts = client.rpc("wa_engine_purge", {}).execute().data
    except APIError as exc:
        if exc.code != _FUNCTION_NOT_FOUND:
            raise
        logger.warning("whatsapp.engine_purge_skipped the database has no engine yet")
        return 0
    if not isinstance(counts, dict):
        return 0
    return sum(value for value in counts.values() if isinstance(value, int))
