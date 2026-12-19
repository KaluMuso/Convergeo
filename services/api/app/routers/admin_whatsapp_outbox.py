"""Read-only admin view of notification_outbox rows for an order."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol

from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

_ORDER_ID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_OUTBOX_SELECT = (
    "id, channel, template, status, attempts, dedupe_key, payload, created_at, updated_at"
)


class ServiceRoleClient(Protocol):
    client: Any


class OutboxRowOut(BaseModel):
    id: str
    channel: str
    template: str | None
    status: str
    attempts: int
    dedupe_key: str
    order_id: str | None = None
    delivery_status: str | None = None
    error_reason: str | None = None
    created_at: datetime
    updated_at: datetime


whatsapp_router = APIRouter(prefix="/whatsapp", tags=["admin-whatsapp"])


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            parsed = datetime.now(UTC)
    else:
        parsed = datetime.now(UTC)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _normalize_order_id(order_id: str) -> str:
    cleaned = order_id.strip()
    if not _ORDER_ID_RE.match(cleaned):
        raise AppError(
            code="validation_error",
            message="order_id must be a UUID",
            http_status=422,
        )
    return cleaned.lower()


def _extract_rows(response: object | None) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _row_matches_order(row: dict[str, Any], order_id: str) -> bool:
    dedupe_key = str(row.get("dedupe_key", ""))
    if f":{order_id}:" in dedupe_key or dedupe_key.endswith(f":{order_id}:whatsapp"):
        return True
    parts = dedupe_key.split(":")
    if len(parts) >= 2 and ":".join(parts[1:-1]) == order_id:
        return True
    payload_raw = row.get("payload")
    payload = payload_raw if isinstance(payload_raw, dict) else {}
    for key in ("order_id", "order_reference"):
        candidate = payload.get(key)
        if isinstance(candidate, str) and candidate.lower() == order_id:
            return True
    return False


def _error_reason(row: dict[str, Any]) -> str | None:
    payload_raw = row.get("payload")
    payload = payload_raw if isinstance(payload_raw, dict) else {}
    suppression = payload.get("suppression_reason")
    if isinstance(suppression, str) and suppression.strip():
        return suppression.strip()
    fallback = payload.get("fallback")
    if isinstance(fallback, dict):
        detail = fallback.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
        reason = fallback.get("reason")
        if isinstance(reason, str) and reason.strip():
            return reason.strip()
    status = str(row.get("status", ""))
    delivery = payload.get("delivery_status")
    if status == "failed":
        return "send_failed"
    if isinstance(delivery, str) and delivery.lower() in {"failed", "undelivered"}:
        return f"whatsapp_{delivery.lower()}"
    return None


def _delivery_status(row: dict[str, Any]) -> str | None:
    payload_raw = row.get("payload")
    payload = payload_raw if isinstance(payload_raw, dict) else {}
    delivery = payload.get("delivery_status")
    if isinstance(delivery, str) and delivery.strip():
        return delivery.strip()
    if payload.get("_delivered") is True:
        return "delivered"
    return None


def _fetch_outbox_for_order(client: Any, order_id: str) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}

    def absorb(response: object | None) -> None:
        for row in _extract_rows(response):
            key = str(row.get("id", ""))
            if key:
                merged[key] = row

    absorb(
        client.table("notification_outbox")
        .select(_OUTBOX_SELECT)
        .contains("payload", {"order_id": order_id})
        .order("created_at")
        .limit(100)
        .execute()
    )
    absorb(
        client.table("notification_outbox")
        .select(_OUTBOX_SELECT)
        .contains("payload", {"order_reference": order_id})
        .order("created_at")
        .limit(100)
        .execute()
    )
    absorb(
        client.table("notification_outbox")
        .select(_OUTBOX_SELECT)
        .ilike("dedupe_key", f"%:{order_id}:%")
        .order("created_at")
        .limit(100)
        .execute()
    )

    rows = list(merged.values())
    rows.sort(key=lambda row: _parse_timestamp(row.get("created_at")))
    return rows


def _to_out(row: dict[str, Any], order_id: str) -> OutboxRowOut:
    return OutboxRowOut(
        id=str(row["id"]),
        channel=str(row.get("channel", "")),
        template=str(row["template"]) if row.get("template") is not None else None,
        status=str(row.get("status", "")),
        attempts=int(row.get("attempts", 0)),
        dedupe_key=str(row.get("dedupe_key", "")),
        order_id=order_id,
        delivery_status=_delivery_status(row),
        error_reason=_error_reason(row),
        created_at=_parse_timestamp(row.get("created_at")),
        updated_at=_parse_timestamp(row.get("updated_at")),
    )


@whatsapp_router.get("/outbox", response_model=list[OutboxRowOut])
def list_order_outbox(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    order_id: Annotated[str, Query(min_length=36, max_length=36)],
) -> list[OutboxRowOut]:
    """List notification_outbox rows tied to a single order (read-only)."""
    normalized = _normalize_order_id(order_id)
    client = service_client.client
    rows = [
        row for row in _fetch_outbox_for_order(client, normalized) if _row_matches_order(row, normalized)
    ]
    return [_to_out(row, normalized) for row in rows]


admin_router.include_router(whatsapp_router)