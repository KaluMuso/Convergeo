"""Shop hours and landmark on WhatsApp. Flag ``wa_vendor_shop``, default off.

A logo is a public image URL. Chat cannot turn a WhatsApp photo into one,
so the reply points at the app for the logo.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from app.errors import AppError
from app.routers.vendor_profile import DAY_KEYS, validate_vendor_hours
from app.services.notifications.whatsapp_guard import whatsapp_recipient_allowed
from app.services.whatsapp.flags import WA_VENDOR_SHOP, flag_enabled
from app.services.whatsapp.identity import resolve_vendor_owner
from app.services.whatsapp.reply import queue_session_reply

logger = logging.getLogger(__name__)

_HOURS = re.compile(
    r"^hours\s+(mon|tue|wed|thu|fri|sat|sun)\s+([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$",
    re.IGNORECASE,
)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _location(client: Any, vendor_id: str) -> dict[str, Any] | None:
    rows = _rows(
        client.table("vendor_locations")
        .select("id, landmark, hours, status")
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    return rows[0] if rows else None


def _vendor_row(client: Any, vendor_id: str) -> dict[str, Any]:
    rows = _rows(
        client.table("vendors").select("id, logo_url").eq("id", vendor_id).limit(1).execute()
    )
    return rows[0] if rows else {}


def _save(client: Any, table: str, row_id: str, values: dict[str, Any]) -> None:
    updater = getattr(client, "update_row", None)
    if updater is not None:
        updater(table, row_id, values)
        return
    client.table(table).update(values).eq("id", row_id).execute()


def _summary(location: dict[str, Any] | None, logo_url: str | None) -> str:
    if location is None:
        return "No shop pin yet. Set the map pin in the app, then send the landmark here."
    landmark = str(location.get("landmark") or "not set")
    raw_hours = location.get("hours")
    hours: dict[str, Any] = raw_hours if isinstance(raw_hours, dict) else {}
    open_days = [
        day
        for day, payload in hours.items()
        if isinstance(payload, dict) and payload.get("closed") is not True
    ]
    logo = "set" if logo_url else "not set (change it in the app)"
    days = ", ".join(open_days) if open_days else "none"
    return (
        f"Landmark: {landmark}\nOpen: {days}\nLogo: {logo}\n"
        "Send: landmark Ibex Hill\nor: hours mon 08:00-17:00"
    )


def handle_vendor_shop(
    client: Any,
    *,
    phone: str,
    text: str,
    inbound_message_id: str | None,
) -> bool:
    stripped = text.strip()
    lowered = stripped.lower()
    if lowered not in {"shop", "logo"} and not lowered.startswith(("landmark ", "hours ")):
        return False
    if not flag_enabled(client, WA_VENDOR_SHOP):
        return False
    if not whatsapp_recipient_allowed(phone):
        return False
    vendor = resolve_vendor_owner(client, phone)
    if vendor is None:
        return False

    if lowered == "logo":
        queue_session_reply(
            client,
            to_phone=phone,
            body="Set the shop logo in the app. A chat photo is not a public logo.",
            inbound_message_id=inbound_message_id,
        )
        return True

    location = _location(client, vendor["vendor_id"])
    if lowered == "shop":
        logo = _vendor_row(client, vendor["vendor_id"]).get("logo_url")
        logo_url = logo if isinstance(logo, str) else None
        queue_session_reply(
            client,
            to_phone=phone,
            body=_summary(location, logo_url),
            inbound_message_id=inbound_message_id,
        )
        return True

    if location is None or not location.get("id"):
        queue_session_reply(
            client,
            to_phone=phone,
            body="Set the map pin in the app first, then send the landmark here.",
            inbound_message_id=inbound_message_id,
        )
        return True

    if lowered.startswith("landmark "):
        landmark = stripped.split(maxsplit=1)[1].strip()
        if len(landmark) < 2 or len(landmark) > 500:
            queue_session_reply(
                client,
                to_phone=phone,
                body="Send a landmark, for example: landmark Ibex Hill",
                inbound_message_id=inbound_message_id,
            )
            return True
        _save(client, "vendor_locations", str(location["id"]), {"landmark": landmark})
        queue_session_reply(
            client,
            to_phone=phone,
            body=f"Landmark saved: {landmark}",
            inbound_message_id=inbound_message_id,
        )
        return True

    match = _HOURS.match(stripped)
    if match is None:
        queue_session_reply(
            client,
            to_phone=phone,
            body="Send: hours mon 08:00-17:00",
            inbound_message_id=inbound_message_id,
        )
        return True
    day = match.group(1).lower()
    if day not in DAY_KEYS:
        return True
    open_time = f"{match.group(2)}:{match.group(3)}"
    close_time = f"{match.group(4)}:{match.group(5)}"
    raw_existing = location.get("hours")
    existing: dict[str, Any] = raw_existing if isinstance(raw_existing, dict) else {}
    proposed = {**existing, day: {"open": open_time, "close": close_time}}
    try:
        cleaned = validate_vendor_hours(proposed)
    except AppError:
        queue_session_reply(
            client,
            to_phone=phone,
            body="Those hours are not valid. Send: hours mon 08:00-17:00",
            inbound_message_id=inbound_message_id,
        )
        return True
    _save(client, "vendor_locations", str(location["id"]), {"hours": cleaned})
    queue_session_reply(
        client,
        to_phone=phone,
        body=f"Hours saved for {day}: {open_time}-{close_time}",
        inbound_message_id=inbound_message_id,
    )
    return True
