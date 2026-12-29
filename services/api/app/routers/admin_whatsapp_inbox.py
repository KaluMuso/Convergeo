"""Read-only admin support inbox for inbound WhatsApp messages (service role only).

The webhook stores customer messages in ``whatsapp_inbound_messages`` when the
``whatsapp_inbound`` flag is on. RLS blocks every client role from that table, so
this is the only way an admin sees them.

Full ``admin`` / ``superadmin`` only (founder decision 2026-12-22): moderators, support
staff and ``rbac_*`` roles are refused in the API, not just hidden in the UI. Every view
writes an audit row, and the list shows only the last four digits of the sender number.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.whatsapp_inbound import inbound_enabled
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

_COLUMNS = (
    "id, from_phone, profile_id, message_type, body, intent, status, "
    "received_at, auto_replied_at, resolved_at"
)
_MAX_LIMIT = 100


class ServiceRoleClient(Protocol):
    client: Any


class InboundMessageOut(BaseModel):
    id: str
    from_phone_masked: str
    profile_id: str | None
    message_type: str
    body: str | None
    intent: str
    status: str
    received_at: datetime
    auto_replied_at: datetime | None
    resolved_at: datetime | None


class WhatsappInboxListOut(BaseModel):
    inbox_enabled: bool
    items: list[InboundMessageOut]
    has_more: bool


inbox_router = APIRouter(prefix="/support", tags=["admin-support"])


def _mask_phone(phone: str) -> str:
    digits = phone.strip()
    if len(digits) <= 4:
        return "****"
    return f"****{digits[-4:]}"


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _to_out(row: dict[str, Any]) -> InboundMessageOut:
    return InboundMessageOut(
        id=str(row["id"]),
        from_phone_masked=_mask_phone(str(row.get("from_phone", ""))),
        profile_id=str(row["profile_id"]) if row.get("profile_id") else None,
        message_type=str(row.get("message_type", "text")),
        body=str(row["body"]) if row.get("body") is not None else None,
        intent=str(row.get("intent", "other")),
        status=str(row.get("status", "open")),
        received_at=_parse_timestamp(row.get("received_at")) or datetime.now(UTC),
        auto_replied_at=_parse_timestamp(row.get("auto_replied_at")),
        resolved_at=_parse_timestamp(row.get("resolved_at")),
    )


def _rows(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


@inbox_router.get("/whatsapp-inbox", response_model=WhatsappInboxListOut)
def list_whatsapp_inbox(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    status: Annotated[Literal["open", "resolved"], Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WhatsappInboxListOut:
    """Newest-first inbound WhatsApp messages; ``open`` = a person must answer."""
    if not inbound_enabled(service_client.client):
        return WhatsappInboxListOut(inbox_enabled=False, items=[], has_more=False)

    # Fetch one extra row to detect whether another page exists.
    fetch_limit = min(limit + 1, _MAX_LIMIT + 1)
    response = (
        service_client.client.table("whatsapp_inbound_messages")
        .select(_COLUMNS)
        .eq("status", status)
        .order("received_at", desc=True)
        .range(offset, offset + fetch_limit - 1)
        .execute()
    )
    rows = _rows(getattr(response, "data", None))
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    out = [_to_out(row) for row in page_rows]
    # Reading customers' messages is itself audited: who looked, at which messages.
    recorder.record(
        action="admin.whatsapp_inbox.view",
        entity_type="whatsapp_inbound_messages",
        entity_id=None,
        before=None,
        after={
            "status": status,
            "count": len(out),
            "offset": offset,
            "message_ids": [m.id for m in out],
        },
    )
    return WhatsappInboxListOut(inbox_enabled=True, items=out, has_more=has_more)


@inbox_router.post("/whatsapp-inbox/{message_id}/mark-handled", response_model=InboundMessageOut)
def mark_whatsapp_inbox_handled(
    message_id: UUID,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> InboundMessageOut:
    """Mark an inbound message resolved. Safe to call when already resolved."""
    if not inbound_enabled(service_client.client):
        raise AppError(
            code="conflict",
            message="whatsapp inbound inbox is off",
            http_status=409,
            details={"message_key": "admin.support.whatsappInbox.inboxOff"},
        )

    client = service_client.client
    lookup = (
        client.table("whatsapp_inbound_messages")
        .select(_COLUMNS)
        .eq("id", str(message_id))
        .maybe_single()
        .execute()
    )
    before = lookup.data if isinstance(getattr(lookup, "data", None), dict) else None
    if not before:
        raise AppError(code="not_found", message="message not found", http_status=404)

    was_resolved = str(before.get("status", "")) == "resolved"
    if not was_resolved:
        now = datetime.now(UTC).isoformat()
        updated = (
            client.table("whatsapp_inbound_messages")
            .update(
                {
                    "status": "resolved",
                    "resolved_at": now,
                    "resolved_by": admin.id,
                }
            )
            .eq("id", str(message_id))
            .eq("status", before.get("status"))
            .select(_COLUMNS)
            .execute()
        )
        rows = _rows(getattr(updated, "data", None))
        if rows:
            before = rows[0]
        else:
            # Another admin moved it concurrently — re-read for an accurate response.
            reload = (
                client.table("whatsapp_inbound_messages")
                .select(_COLUMNS)
                .eq("id", str(message_id))
                .maybe_single()
                .execute()
            )
            reloaded = reload.data if isinstance(getattr(reload, "data", None), dict) else None
            if not reloaded:
                raise AppError(code="not_found", message="message not found", http_status=404)
            before = reloaded

    out = _to_out(before)
    recorder.record(
        action="admin.whatsapp_inbox.mark_handled",
        entity_type="whatsapp_inbound_messages",
        entity_id=out.id,
        before={"status": "open"} if not was_resolved else {"status": "resolved"},
        after={
            "message_id": out.id,
            "status": out.status,
            "from_phone_masked": out.from_phone_masked,
            "already_resolved": was_resolved,
        },
    )
    return out


admin_router.include_router(inbox_router)