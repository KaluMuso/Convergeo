"""Inbound WhatsApp messages: store, answer "where is my order", else route to admin.

Behind the DB flag ``whatsapp_inbound`` (missing row = OFF, so the webhook keeps only
logging unknown messages). Every message is stored once (unique ``wa_message_id``), so
Meta retries never double-reply. Order status is only ever sent to the number on a
profile whose auth phone is confirmed. Replies go through the production WhatsApp guard
(master switch + allowlist); a blocked or failed reply leaves the message ``open`` in
the admin support inbox. Phone numbers are logged masked only.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx
from app.logging import error_fields
from app.services.notifications.templates.whatsapp import (
    DEFAULT_API_VERSION,
    WHATSAPP_ACCESS_TOKEN_ENV,
    WHATSAPP_API_VERSION_ENV,
    WHATSAPP_PHONE_NUMBER_ID_ENV,
    WHATSAPP_TOKEN_ENV,
)
from app.services.notifications.whatsapp_guard import mask_recipient, whatsapp_recipient_allowed
from app.services.whatsapp_consent import has_active_stop

logger = logging.getLogger(__name__)

INBOUND_FLAG = "whatsapp_inbound"
INBOUND_TABLE = "whatsapp_inbound_messages"
MAX_BODY_CHARS = 2000
RETENTION_DAYS = 90
_FALLBACK_LOCALE = "en"

_ORDER_STATUS_RE = re.compile(
    r"(where\s+is\s+my\s+order|where'?s\s+my\s+order|order\s+status|track(ing)?\s+(my\s+)?order"
    r"|status\s+of\s+my\s+order|delivery\s+status|\bord-[a-z0-9]{4,})",
    re.IGNORECASE,
)
# A request that needs a person even when it mentions an order: never auto-answer it.
_NEEDS_HUMAN_RE = re.compile(
    r"\b(cancel\w*|refund\w*|return\w*|complain\w*|damag\w*|broken|wrong|missing|stolen|"
    r"scam\w*|fraud\w*|dispute\w*|charge\w*|overcharg\w*|double\s+paid)\b",
    re.IGNORECASE,
)

SendText = Callable[[str, str], bool]
LoadMessages = Callable[[str], dict[str, Any]]


_EXPLICIT_ORDER_REF_RE = re.compile(r"\bord-[a-z0-9]{4,}", re.IGNORECASE)


def classify_intent(text: str | None) -> str:
    if text and _ORDER_STATUS_RE.search(text) and not _NEEDS_HUMAN_RE.search(text):
        return "order_status"
    return "other"


def inbound_enabled(client: Any) -> bool:
    """DB flag, fail closed: missing row or any read error means OFF."""
    try:
        data = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", INBOUND_FLAG)
            .maybe_single()
            .execute()
            .data
        )
    except Exception:
        logger.warning("whatsapp_inbound flag read failed", extra=error_fields())
        return False
    return isinstance(data, dict) and data.get("enabled") is True


def send_text_reply(to_phone: str, body: str) -> bool:
    """Free-form text inside the 24h customer-service window, via the official API only."""
    text = {"preview_url": False, "body": body}
    return send_session_message(to_phone, "text", text) is True


def send_session_message(
    to_phone: str, kind: Literal["text", "interactive"], content: dict[str, Any]
) -> bool | None:
    """True on acceptance, False on rejection, None if delivery is uncertain."""
    digits = re.sub(r"\D", "", to_phone)
    if not digits or not whatsapp_recipient_allowed(digits):
        return False
    token = (
        os.environ.get(WHATSAPP_TOKEN_ENV, "").strip()
        or os.environ.get(WHATSAPP_ACCESS_TOKEN_ENV, "").strip()
    )
    phone_id = os.environ.get(WHATSAPP_PHONE_NUMBER_ID_ENV, "").strip()
    if not token or not phone_id.isdigit():
        return False
    version = os.environ.get(WHATSAPP_API_VERSION_ENV, "").strip() or DEFAULT_API_VERSION
    try:
        response = httpx.post(
            f"https://graph.facebook.com/{version}/{phone_id}/messages",
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": digits,
                "type": kind,
                kind: content,
            },
            headers={"Authorization": f"Bearer {token}"},
            timeout=5.0,
        )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        return False
    except httpx.HTTPError:
        logger.warning(
            "whatsapp inbound reply transport error", extra={"to": mask_recipient(digits)}
        )
        return None
    if response.is_success:
        return True
    # A gateway timeout or server error may follow an accepted send.
    if response.is_client_error and response.status_code != 408:
        return False
    return None


def _message(messages: dict[str, Any], key: str, **fmt: str) -> str | None:
    section = messages.get("inbound")
    if not isinstance(section, dict):
        return None
    node: Any = section
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    if isinstance(node, str) and node.strip():
        return node.strip().format(**fmt) if fmt else node.strip()
    return None


def _text(load: LoadMessages, locale: str, key: str, **fmt: str) -> str:
    for candidate in (locale.strip().lower(), _FALLBACK_LOCALE):
        value = _message(load(candidate), key, **fmt)
        if value:
            return value
    return ""


def _sender_owns_confirmed_phone(client: Any, user_id: str, sender: str) -> bool:
    """True only when the auth user's CONFIRMED phone equals the number that wrote to us."""
    try:
        user = getattr(client.auth.admin.get_user_by_id(user_id), "user", None)
    except Exception:
        return False
    if getattr(user, "phone_confirmed_at", None) is None:
        return False
    confirmed = re.sub(r"\D", "", str(getattr(user, "phone", "") or ""))
    return bool(confirmed) and confirmed == re.sub(r"\D", "", sender)


def _latest_order(client: Any, customer_id: str) -> dict[str, Any] | None:
    data = (
        client.table("orders")
        .select("id,status")
        .eq("customer_id", customer_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
        .data
    )
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _update(client: Any, wa_message_id: str, values: dict[str, Any]) -> None:
    client.table(INBOUND_TABLE).update(values).eq("wa_message_id", wa_message_id).execute()


def handle_inbound_message(
    client: Any,
    *,
    sender: str,
    item: dict[str, Any],
    profile: dict[str, Any] | None,
    load_messages: LoadMessages,
    send: SendText = send_text_reply,
) -> str:
    """Return: disabled | duplicate | stored | auto_replied."""
    if not inbound_enabled(client):
        return "disabled"
    wa_id = item.get("id")
    if not isinstance(wa_id, str) or not wa_id:
        return "disabled"
    text_node = item.get("text")
    body = text_node.get("body") if isinstance(text_node, dict) else None
    body = body[:MAX_BODY_CHARS] if isinstance(body, str) else None
    intent = classify_intent(body)
    profile_id = profile.get("id") if isinstance(profile, dict) else None

    inserted = (
        client.table(INBOUND_TABLE)
        .upsert(
            {
                "wa_message_id": wa_id,
                "from_phone": re.sub(r"\D", "", sender),
                "profile_id": profile_id,
                "message_type": str(item.get("type") or "unknown")[:32],
                "body": body,
                "intent": intent,
                "status": "open",
            },
            on_conflict="wa_message_id",
            ignore_duplicates=True,
        )
        .execute()
        .data
    )
    if not inserted:
        return "duplicate"

    if intent != "order_status" or not isinstance(profile_id, str):
        return "stored"
    if not _sender_owns_confirmed_phone(client, profile_id, sender):
        return "stored"
    if has_active_stop(client, profile_id=profile_id):
        # They sent STOP and have not started again: the message is kept for a person, but
        # nothing is sent back automatically.
        return "stored"
    if isinstance(body, str) and _EXPLICIT_ORDER_REF_RE.search(body):
        # They named a specific order; we only know their newest one, so a canned status could
        # describe the wrong order. Leave it open for a person.
        return "stored"

    locale = str(profile.get("locale") or _FALLBACK_LOCALE) if profile else _FALLBACK_LOCALE
    order = _latest_order(client, profile_id)
    if order is None:
        reply = _text(load_messages, locale, "noOrders")
    else:
        ref = str(order.get("id", ""))[:8].upper()
        status = str(order.get("status", ""))
        reply = _text(load_messages, locale, f"orderStatus.{status}", ref=ref)
    if not reply or not send(sender, reply):
        return "stored"
    if order is None:
        # The "no order found" text promises a person will follow up, so the row must stay in the
        # open human queue. Record that the acknowledgement went out, but do not close it.
        _update(client, wa_id, {"auto_replied_at": datetime.now(UTC).isoformat()})
        return "stored"
    _update(
        client, wa_id, {"status": "auto_replied", "auto_replied_at": datetime.now(UTC).isoformat()}
    )
    return "auto_replied"


def purge_old_inbound_messages(
    client: Any,
    *,
    now: datetime | None = None,
    retention_days: int = RETENTION_DAYS,
) -> int:
    """Delete inbound messages received more than ``retention_days`` ago; returns the count.

    Message text and phone numbers are customer data, so they are not kept forever. Run
    daily by an n8n schedule through ``POST /internal/privacy/whatsapp-inbound-purge-tick``.
    """
    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    # STOP/START rows are the consent ledger, not message history: they are kept so a person's
    # opt-out can still be proved.
    response = (
        client.table(INBOUND_TABLE)
        .delete()
        .lt("received_at", cutoff.isoformat())
        .not_.like("message_type", "consent_%")
        .execute()
    )
    rows = getattr(response, "data", None)
    return len(rows) if isinstance(rows, list) else 0


ERASED_ID_PREFIX = "erased:"
_ERASE_BATCH = 500


def erase_inbound_for_account(client: Any, *, profile_id: str, phone: str | None) -> None:
    """On account deletion: remove every trace of the person's number from their messages.

    Covers rows linked to the profile and rows stored only by phone digits with no profile
    (a message from a number that was not yet linked), STOP/START rows included. Message text
    and the stored number are cleared, and so is Meta's message id: a wamid base64-encodes the
    sender's phone, so it is replaced by ``erased:<row id>`` (unique per row, so rows cannot
    collide). The row itself stays for counts and as proof of an opt-out. Running it twice
    changes nothing.
    """
    digits = re.sub(r"\D", "", phone or "")
    # Rows linked to this profile, then rows with this number that belong to no profile. A row
    # linked to another profile is left alone even if it shares the number: profiles.phone is
    # neither verified nor unique, so the number alone does not prove whose message it is.
    filters: list[tuple[str, str, bool]] = [("profile_id", profile_id, False)]
    if digits:
        filters.append(("from_phone", digits, True))
    for column, value, unlinked_only in filters:
        for _ in range(1000):  # bounded: a failed write raises, so this always ends
            query = (
                client.table(INBOUND_TABLE)
                .select("id")
                .eq(column, value)
                .not_.like("wa_message_id", f"{ERASED_ID_PREFIX}%")
            )
            if unlinked_only:
                query = query.is_("profile_id", "null")
            rows = query.limit(_ERASE_BATCH).execute().data
            ids = [
                r["id"] for r in rows or [] if isinstance(r, dict) and isinstance(r.get("id"), str)
            ]
            if not ids:
                break
            for row_id in ids:
                client.table(INBOUND_TABLE).update(
                    {"body": None, "from_phone": "", "wa_message_id": f"{ERASED_ID_PREFIX}{row_id}"}
                ).eq("id", row_id).execute()
