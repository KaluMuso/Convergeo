"""Public signup information. No profile, inbox record or media download required."""

from __future__ import annotations

import hmac
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.ratelimit import bump_rate_counter
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.flags import WA_JOIN_INFO, flag_enabled
from app.services.whatsapp.guard import RATE_SCOPE, STALE_AFTER, is_stale
from app.services.whatsapp.phones import e164, rows
from app.services.whatsapp.vendor_menu import clean_command
from app.services.whatsapp_consent import profile_stop_state
from app.services.whatsapp_inbound import send_text_reply

_WELCOME = (
    "Welcome to Convergeo. What do you do? 1 Shop or market 2 Services 3 Events "
    "4 Wholesale or maker 5 Delivery"
)
_OPTIONS = {
    "join 1": "Register your shop or market stall.",
    "join 2": "Register your services. Bookings are open.",
    "join 3": "Register your events. Bookings are open.",
    "join 4": "Register as a wholesaler or maker.",
    "join 5": "Register for delivery work.",
}
_LIVE = {"join 2": "services_live", "join 3": "events_live"}


def _reply(client: Any, command: str) -> str:
    if command not in _OPTIONS:
        return _WELCOME
    line = _OPTIONS[command]
    if command in _LIVE and not flag_enabled(client, _LIVE[command]):
        line = "You can register now. We will tell you when bookings open."
    return (
        f"{line}\nSend ID photos only in the app, never on WhatsApp.\n"
        "https://vendor.vergeo5.com/en/signup"
    )


def _key(secret: str, purpose: str, value: str) -> str:
    digest = hmac.digest(secret.encode(), f"join:{purpose}:{value}".encode(), "sha256")
    return f"join:{purpose}:{digest.hex()}"


def remember_unknown_stop(client: Any, phone: str, secret: str) -> None:
    """A sender without a profile has nowhere to save a WhatsApp preference."""
    number = e164(phone)
    if not number or not secret or not flag_enabled(client, WA_JOIN_INFO):
        return
    _claim(client, _key(secret, "stop", number), "infinity")


def _claim(client: Any, key: str, expiry: str) -> bool:
    """One atomic claim per opaque key, even when a retry crosses midnight."""
    result = (
        client.table("rate_counters")
        .upsert(
            {
                "scope": RATE_SCOPE,
                "key": key,
                "window_start": "1970-01-01T00:00:00Z",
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
    text = message.get("text")
    body = text.get("body") if isinstance(text, dict) else None
    if not isinstance(body, str) or "image" in message:
        return False
    command = clean_command(body).lower()
    if command not in {"join", "sell", "vendor"} and command not in _OPTIONS:
        return False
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
    reply = _reply(client, command)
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
        send_text_reply(number, reply)
    return True
