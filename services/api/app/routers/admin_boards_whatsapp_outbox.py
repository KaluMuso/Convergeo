"""Read-only admin board: WhatsApp notification outbox queue with masked destinations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.admin_pii import mask_phone_last4
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from fastapi import APIRouter, Depends
from pydantic import BaseModel

boards_router = APIRouter(prefix="/boards", tags=["admin-boards"])

_PHONE_KEYS = ("to", "to_e164", "phone", "msisdn", "recipient_phone", "whatsapp_e164")


class ServiceRoleClient(Protocol):
    client: Any


class WhatsAppOutboxRow(BaseModel):
    id: UUID
    template: str | None = None
    status: str
    attempts: int
    next_retry_at: datetime | None = None
    created_at: datetime
    destination_masked: str | None = None


class WhatsAppOutboxBoardOut(BaseModel):
    items: list[WhatsAppOutboxRow]


def _parse_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _mask_destination(payload: dict[str, Any]) -> str | None:
    for key in _PHONE_KEYS:
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip():
            return mask_phone_last4(raw.strip())
    params = payload.get("params")
    if isinstance(params, dict):
        for key in _PHONE_KEYS:
            raw = params.get(key)
            if isinstance(raw, str) and raw.strip():
                return mask_phone_last4(raw.strip())
    return None


@boards_router.get("/whatsapp-outbox", response_model=WhatsAppOutboxBoardOut)
def whatsapp_outbox_board(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> WhatsAppOutboxBoardOut:
    response = (
        service_client.client.table("notification_outbox")
        .select("id, template, status, attempts, next_retry_at, created_at, payload")
        .eq("channel", "whatsapp")
        .order("created_at", desc=True)
        .limit(100)
        .execute()
    )
    rows = response.data if isinstance(response.data, list) else []
    items: list[WhatsAppOutboxRow] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        payload_raw = row.get("payload")
        payload = payload_raw if isinstance(payload_raw, dict) else {}
        items.append(
            WhatsAppOutboxRow(
                id=row["id"],
                template=str(row.get("template")) if row.get("template") else None,
                status=str(row.get("status") or ""),
                attempts=int(row.get("attempts") or 0),
                next_retry_at=_parse_timestamp(row.get("next_retry_at")),
                created_at=_parse_timestamp(row.get("created_at")) or datetime.now(UTC),
                destination_masked=_mask_destination(payload),
            )
        )
    return WhatsAppOutboxBoardOut(items=items)


admin_router.include_router(boards_router)
