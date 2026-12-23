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

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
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


@inbox_router.get("/whatsapp-inbox", response_model=list[InboundMessageOut])
def list_whatsapp_inbox(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
    status: Annotated[Literal["open", "auto_replied", "resolved"], Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=_MAX_LIMIT)] = 50,
) -> list[InboundMessageOut]:
    """Newest-first inbound WhatsApp messages; ``open`` = a person must answer."""
    response = (
        service_client.client.table("whatsapp_inbound_messages")
        .select(_COLUMNS)
        .eq("status", status)
        .order("received_at", desc=True)
        .limit(limit)
        .execute()
    )
    data = getattr(response, "data", None)
    rows = [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    out = [_to_out(row) for row in rows]
    # Reading customers' messages is itself audited: who looked, at which messages.
    recorder.record(
        action="admin.whatsapp_inbox.view",
        entity_type="whatsapp_inbound_messages",
        entity_id=None,
        before=None,
        after={"status": status, "count": len(out), "message_ids": [m.id for m in out]},
    )
    return out


admin_router.include_router(inbox_router)
