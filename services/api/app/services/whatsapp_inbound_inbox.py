"""WhatsApp Cloud API inbound support inbox (flag ``whatsapp_inbound_inbox``)."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from app.errors import AppError
from app.routers.admin_support import mask_phone
from app.services.notifications.adapters.base import FailureKind
from app.services.notifications.adapters.whatsapp import (
    GRAPH_API_BASE,
    _extract_error_fields,
    _resolve_access_token,
    _resolve_api_version,
    _resolve_phone_number_id,
    classify_whatsapp_error,
)
from app.services.notifications.dedupe import enqueue_outbox_row

logger = logging.getLogger(__name__)

FLAG = "whatsapp_inbound_inbox"
TABLE = "whatsapp_inbound_messages"
CONFIG_ALERT_EMAIL = "whatsapp_inbound_alert_email"
CONFIG_INBOX_URL = "whatsapp_inbound_admin_inbox_url"
ALERT_TEMPLATE = "whatsapp_inbound_alert"
ALERT_EVENT = "whatsapp_inbound_alert"
CUSTOMER_SERVICE_WINDOW = timedelta(hours=24)

WHATSAPP_PHONE_NUMBER_ID_ENV = "WHATSAPP_PHONE_NUMBER_ID"
WHATSAPP_TOKEN_ENV = "WHATSAPP_TOKEN"


class _Client(Protocol):
    def table(self, name: str) -> Any: ...


def _extract_data(response: object | None) -> Any:
    if response is None:
        return None
    return getattr(response, "data", None)


def normalize_peer_phone(raw: str) -> str:
    digits = "".join(ch for ch in raw.strip() if ch.isdigit())
    if not digits:
        msg = "invalid WhatsApp sender phone"
        raise ValueError(msg)
    return digits


def flag_enabled(client: _Client) -> bool:
    try:
        response = (
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", FLAG)
            .maybe_single()
            .execute()
        )
        row = _extract_data(response)
    except Exception:
        return False
    return bool(isinstance(row, dict) and row.get("enabled") is True)


def _config_string(client: _Client, key: str) -> str | None:
    try:
        response = (
            client.table("platform_config")
            .select("value")
            .eq("key", key)
            .maybe_single()
            .execute()
        )
        row = _extract_data(response)
    except Exception:
        return None
    if not isinstance(row, dict):
        return None
    value = row.get("value")
    if isinstance(value, str) and value.strip():
        return value.strip().strip('"')
    return None


def _alert_email(client: _Client) -> str | None:
    configured = _config_string(client, CONFIG_ALERT_EMAIL)
    if configured:
        return configured
    override = os.environ.get("WHATSAPP_INBOUND_ALERT_EMAIL", "").strip()
    return override or None


def _inbox_url(client: _Client) -> str:
    default = "https://admin.vergeo5.com/en/support/whatsapp"
    configured = _config_string(client, CONFIG_INBOX_URL)
    if configured and configured.startswith("https://admin."):
        return configured
    override = os.environ.get("WHATSAPP_INBOUND_ADMIN_INBOX_URL", "").strip()
    if override.startswith("https://admin."):
        return override
    return default


def store_inbound_text(
    client: _Client,
    *,
    wa_message_id: str,
    peer_phone: str,
    body_text: str,
) -> bool:
    """Insert inbound row; return True when a new row was stored (not a duplicate)."""
    peer = normalize_peer_phone(peer_phone)
    trimmed = body_text.strip()
    if not trimmed:
        return False

    try:
        response = (
            client.table(TABLE)
            .insert(
                {
                    "wa_message_id": wa_message_id,
                    "peer_phone": peer,
                    "direction": "inbound",
                    "body_text": trimmed[:4096],
                }
            )
            .execute()
        )
    except Exception as exc:
        message = str(exc).lower()
        if "duplicate" in message or "unique" in message or "23505" in message:
            return False
        raise
    rows = _extract_data(response)
    return isinstance(rows, list) and bool(rows)


def enqueue_inbound_alert_email(
    client: _Client,
    *,
    wa_message_id: str,
    peer_phone: str,
) -> None:
    to = _alert_email(client)
    if not to:
        logger.info(
            "whatsapp inbound alert skipped: no alert email configured",
            extra={"wa_message_id": wa_message_id},
        )
        return

    masked = mask_phone(peer_phone) or "unknown"
    inbox_url = _inbox_url(client)
    try:
        enqueue_outbox_row(
            client,
            event_type=ALERT_EVENT,
            entity_id=wa_message_id,
            channel="email",
            template=ALERT_TEMPLATE,
            payload={
                "email": to,
                "locale": "en",
                "masked_phone": masked,
                "inbox_url": inbox_url,
            },
        )
    except Exception:
        logger.warning(
            "Failed to enqueue WhatsApp inbound alert email",
            exc_info=True,
            extra={"wa_message_id": wa_message_id},
        )


def list_conversations(client: _Client, *, limit: int = 50) -> list[dict[str, Any]]:
    response = (
        client.table(TABLE)
        .select("peer_phone, body_text, direction, read_at, created_at")
        .order("created_at", desc=True)
        .limit(500)
        .execute()
    )
    rows = _extract_data(response)
    if not isinstance(rows, list):
        return []

    by_peer: dict[str, dict[str, Any]] = {}
    unread_totals: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        peer = str(row.get("peer_phone") or "")
        if not peer:
            continue
        if str(row.get("direction")) == "inbound" and row.get("read_at") is None:
            unread_totals[peer] = unread_totals.get(peer, 0) + 1
        if peer in by_peer:
            continue
        preview = str(row.get("body_text") or "")[:120]
        by_peer[peer] = {
            "peer_phone": peer,
            "masked_phone": mask_phone(peer),
            "last_message_at": row.get("created_at"),
            "last_preview": preview,
            "unread_count": 0,
        }

    for peer, count in unread_totals.items():
        if peer in by_peer:
            by_peer[peer]["unread_count"] = count

    conversations = sorted(
        by_peer.values(),
        key=lambda item: str(item.get("last_message_at") or ""),
        reverse=True,
    )
    return conversations[:limit]


def list_messages(client: _Client, *, peer_phone: str, limit: int = 100) -> list[dict[str, Any]]:
    peer = normalize_peer_phone(peer_phone)
    response = (
        client.table(TABLE)
        .select(
            "id, wa_message_id, peer_phone, direction, body_text, "
            "read_at, admin_actor_id, created_at"
        )
        .eq("peer_phone", peer)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    rows = _extract_data(response)
    if not isinstance(rows, list):
        return []
    ordered = [dict(row) for row in rows]
    ordered.reverse()
    return ordered


def mark_conversation_read(client: _Client, *, peer_phone: str) -> int:
    peer = normalize_peer_phone(peer_phone)
    now = datetime.now(UTC).isoformat()
    response = (
        client.table(TABLE)
        .update({"read_at": now})
        .eq("peer_phone", peer)
        .eq("direction", "inbound")
        .is_("read_at", "null")
        .execute()
    )
    updated = _extract_data(response)
    return len(updated) if isinstance(updated, list) else 0


def _latest_inbound_at(client: _Client, peer: str) -> datetime | None:
    response = (
        client.table(TABLE)
        .select("created_at")
        .eq("peer_phone", peer)
        .eq("direction", "inbound")
        .order("created_at", desc=True)
        .limit(1)
        .maybe_single()
        .execute()
    )
    row = _extract_data(response)
    if not isinstance(row, dict):
        return None
    raw = row.get("created_at")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def assert_within_customer_service_window(client: _Client, peer_phone: str) -> None:
    peer = normalize_peer_phone(peer_phone)
    latest = _latest_inbound_at(client, peer)
    if latest is None:
        raise AppError(
            code="whatsapp_session_closed",
            message="No inbound WhatsApp message exists for this conversation",
            http_status=422,
            details={"message_key": "admin.support.whatsapp.errors.noInbound"},
        )
    if datetime.now(UTC) - latest > CUSTOMER_SERVICE_WINDOW:
        raise AppError(
            code="whatsapp_session_closed",
            message=(
                "The 24-hour WhatsApp customer-service window has closed. "
                "The customer must message again before you can reply."
            ),
            http_status=422,
            details={"message_key": "admin.support.whatsapp.errors.windowClosed"},
        )


def _send_whatsapp_text_sync(*, to_phone: str, body: str) -> str:
    """Send a session text message via Cloud API; return outbound wa message id."""
    phone_number_id = _resolve_phone_number_id(WHATSAPP_PHONE_NUMBER_ID_ENV)
    access_token = _resolve_access_token(WHATSAPP_TOKEN_ENV)
    api_version = _resolve_api_version()
    url = f"{GRAPH_API_BASE}/{api_version}/{phone_number_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": normalize_peer_phone(to_phone),
        "type": "text",
        "text": {"preview_url": False, "body": body[:4096]},
    }
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=15.0) as http:
        response = http.post(url, json=payload, headers=headers)
    if response.is_success:
        body_json = response.json()
        messages = body_json.get("messages") if isinstance(body_json, dict) else None
        if isinstance(messages, list) and messages and isinstance(messages[0], dict):
            mid = messages[0].get("id")
            if isinstance(mid, str):
                return mid
        return "sent"

    error_code, error_subcode, error_message = _extract_error_fields(response.json())
    failure_kind = classify_whatsapp_error(
        http_status=response.status_code,
        error_code=error_code,
        error_subcode=error_subcode,
        error_message=error_message,
    )
    detail = error_message or response.text
    raise AppError(
        code="whatsapp_send_failed",
        message=detail[:500],
        http_status=502 if failure_kind == FailureKind.RETRYABLE else 422,
    )


async def send_admin_reply(
    client: _Client,
    *,
    peer_phone: str,
    body_text: str,
    admin_actor_id: str,
    outbound_wa_message_id: str,
) -> dict[str, Any]:
    peer = normalize_peer_phone(peer_phone)
    trimmed = body_text.strip()
    if not trimmed:
        raise AppError(
            code="validation_error",
            message="Reply body is required",
            http_status=422,
        )

    assert_within_customer_service_window(client, peer)

    pending_row = {
        "wa_message_id": outbound_wa_message_id,
        "peer_phone": peer,
        "direction": "outbound",
        "body_text": trimmed[:4096],
        "admin_actor_id": admin_actor_id,
    }
    response = client.table(TABLE).insert(pending_row).execute()
    stored = _extract_data(response)
    persisted = (
        dict(stored[0])
        if isinstance(stored, list) and stored and isinstance(stored[0], dict)
        else dict(pending_row)
    )

    wa_id = await asyncio.to_thread(_send_whatsapp_text_sync, to_phone=peer, body=trimmed)
    persisted["cloud_api_message_id"] = wa_id
    return persisted