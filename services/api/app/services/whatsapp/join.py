"""Public signup information. No profile, inbox record or media download required."""

from __future__ import annotations

import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.ratelimit import bump_rate_counter
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.flags import WA_JOIN_INFO, flag_enabled
from app.services.whatsapp.guard import RATE_SCOPE, STALE_AFTER, is_stale
from app.services.whatsapp.phones import e164, rows
from app.services.whatsapp.vendor_menu import clean_command
from app.services.whatsapp_consent import meta_timestamp_iso, profile_stop_state
from app.services.whatsapp_inbound import send_session_message, send_text_reply

logger = logging.getLogger(__name__)

_WELCOME = (
    "Welcome to Convergeo. What do you do? 1 Shop or market 2 Services 3 Events "
    "4 Wholesale or maker 5 Delivery"
)
_OPTIONS = {
    "shop": ("Shop or market", "Register your shop or market stall."),
    "services": ("Services", "Register your services. Bookings are open."),
    "events": ("Events", "Register your events. Bookings are open."),
    "wholesale": ("Wholesale or maker", "Register as a wholesaler or maker."),
    "delivery": ("Delivery", "Register for delivery work."),
}
_LIVE = {"services": "services_live", "events": "events_live"}


def _choice(message: dict[str, Any]) -> str | None:
    """Return 'list', a fixed signup type, or None for unrelated messages."""
    if "image" in message:
        return None
    text = message.get("text")
    body = text.get("body") if isinstance(text, dict) else None
    if isinstance(body, str):
        command = clean_command(body).lower()
        if command in {"join", "sell", "vendor"}:
            return "list"
        for index, (kind, (title, _)) in enumerate(_OPTIONS.items(), 1):
            if command in {f"join {index}", f"join {kind}", f"join {title.lower()}"}:
                return kind
        return None
    interactive = message.get("interactive")
    if not isinstance(interactive, dict) or interactive.get("type") != "list_reply":
        return None
    reply = interactive.get("list_reply")
    if isinstance(reply, dict):
        for kind in _OPTIONS:
            if reply.get("id") == f"join:{kind}":
                return kind
    return None


def _reply(client: Any, choice: str) -> dict[str, Any]:
    if choice == "list":
        options = [{"id": f"join:{kind}", "title": title} for kind, (title, _) in _OPTIONS.items()]
        return {
            "type": "list",
            "body": {"text": "Welcome to Convergeo. What do you do?"},
            "action": {"button": "Choose", "sections": [{"rows": options}]},
        }
    line = _OPTIONS[choice][1]
    if choice in _LIVE and not flag_enabled(client, _LIVE[choice]):
        line = (
            "You can register and do your ID check now. Bookings are not open yet. "
            "We will tell you when they are."
        )
    return {
        "type": "cta_url",
        "body": {"text": f"{line}\nSend ID photos only on the website, never on WhatsApp."},
        "action": {
            "name": "cta_url",
            "parameters": {
                "display_text": "Register",
                "url": f"https://vendor.vergeo5.com/en/signup?type={choice}&src=whatsapp",
            },
        },
    }


def _key(secret: str, purpose: str, value: str) -> str:
    digest = hmac.digest(secret.encode(), f"join:{purpose}:{value}".encode(), "sha256")
    return f"join:{purpose}:{digest.hex()}"


def unknown_consent(client: Any, phone: str, secret: str, kind: str, timestamp: str | None) -> None:
    """Only a fresh, strictly later START can clear an anonymous STOP."""
    try:
        number = e164(phone)
        if not number or not secret or not flag_enabled(client, WA_JOIN_INFO):
            return
        key = _key(secret, "stop", number)
        sent = meta_timestamp_iso(timestamp)
        if kind == "stop":
            _claim(client, key, "infinity", start=sent or datetime.now(UTC).isoformat())
        elif kind == "start" and sent and not is_stale({"timestamp": timestamp}):
            # Compare in the delete itself so a concurrent STOP always wins.
            (
                client.table("rate_counters")
                .delete()
                .eq("scope", RATE_SCOPE)
                .eq("key", key)
                .lt("window_start", sent)
                .execute()
            )
    except Exception as exc:
        logger.warning("whatsapp.join_consent_failed", extra={"error_type": type(exc).__name__})


def _claim(client: Any, key: str, expiry: str, *, start: str = "1970-01-01T00:00:00Z") -> bool:
    """One atomic claim per opaque key, even when a retry crosses midnight."""
    result = (
        client.table("rate_counters")
        .upsert(
            {
                "scope": RATE_SCOPE,
                "key": key,
                "window_start": start,
                "count": 1,
                "expires_at": expiry,
            },
            on_conflict="scope,key,window_start",
            ignore_duplicates=True,
        )
        .execute()
    )
    return bool(rows(result))


def _blocked(client: Any, number: str, secret: str) -> bool:
    profiles = rows(
        client.table("profiles")
        .select("notif_prefs, whatsapp_stop_at, whatsapp_opt_in_at")
        .in_("phone", [number, number[1:]])
        .execute()
    )
    for profile in profiles:
        prefs = profile.get("notif_prefs") or {}
        if prefs.get("whatsapp") is False or profile_stop_state(profile) != "clear":
            return True
    if profiles and all(p.get("whatsapp_opt_in_at") for p in profiles):
        return False
    return bool(
        rows(
            client.table("rate_counters")
            .select("count")
            .eq("scope", RATE_SCOPE)
            .eq("key", _key(secret, "stop", number))
            .limit(1)
            .execute()
        )
    )


def handle_join(client: Any, *, phone: str, message: dict[str, Any], secret: str) -> bool:
    try:
        choice = _choice(message)
        if choice is None:
            return False
        return _handle_choice(client, phone, message, secret, choice)
    except Exception as exc:
        # Do not expose provider text or fall through to another paid reply.
        logger.warning("whatsapp.join_failed", extra={"error_type": type(exc).__name__})
        return True


def _handle_choice(
    client: Any, phone: str, message: dict[str, Any], secret: str, choice: str
) -> bool:
    if not flag_enabled(client, WA_JOIN_INFO):
        return False
    number = e164(phone)
    message_id = message.get("id")
    if (
        not number
        or not secret
        or not whatsapp_recipient_allowed(number)
        or not isinstance(message_id, str)
        or not message_id.strip()
        or is_stale(message)
    ):
        return True
    if rows(
        client.table("whatsapp_vendor_numbers")
        .select("vendor_id")
        .eq("phone", number)
        .is_("revoked_at", "null")
        .limit(1)
        .execute()
    ):
        return False

    sent = datetime.fromtimestamp(int(message["timestamp"]), UTC)
    if not _claim(client, _key(secret, "message", message_id), (sent + STALE_AFTER).isoformat()):
        return True
    reply = _reply(client, choice)
    if _blocked(client, number, secret):
        return True
    allowed, _ = bump_rate_counter(
        scope=RATE_SCOPE,
        key=_key(secret, "daily", number),
        window=timedelta(days=1),
        limit=5,
        client=client,
    )
    if allowed:
        accepted = send_session_message(number, "interactive", reply)
        if choice == "list" and accepted is False and not _blocked(client, number, secret):
            send_text_reply(number, _WELCOME)
    return True
