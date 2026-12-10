"""Admin API for the WhatsApp inbound support inbox."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.auth import CurrentUser, get_current_user, require_role
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services import whatsapp_inbound_inbox as inbox
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

whatsapp_router = APIRouter(prefix="/support/whatsapp", tags=["admin-support-whatsapp"])


class ServiceRoleClient(Protocol):
    client: Any


class ConversationOut(BaseModel):
    peer_phone: str
    masked_phone: str | None
    last_message_at: datetime | None
    last_preview: str
    unread_count: int


class MessageOut(BaseModel):
    id: UUID
    wa_message_id: str
    peer_phone: str
    direction: str
    body_text: str
    read_at: datetime | None
    admin_actor_id: UUID | None
    created_at: datetime


class MarkReadRequest(BaseModel):
    peer_phone: str = Field(min_length=3, max_length=32)


class MarkReadResponse(BaseModel):
    marked: int


class ReplyRequest(BaseModel):
    message_id: UUID
    peer_phone: str = Field(min_length=3, max_length=32)
    body: str = Field(min_length=1, max_length=4096)


class ReplyResponse(BaseModel):
    id: UUID
    cloud_api_message_id: str
    deduped: bool = False


def _require_inbox_flag(service_client: ServiceRoleClient) -> None:
    if not inbox.flag_enabled(service_client.client):
        raise AppError(
            code="feature_disabled",
            message="WhatsApp inbound inbox is not enabled",
            http_status=404,
            details={"message_key": "admin.support.whatsapp.errors.disabled"},
        )


def _rate_limit_reply(
    request: Request,
    actor_id: str,
    service_client: ServiceRoleClient,
) -> None:
    ip = get_client_ip(request)
    allowed_ip, retry_ip = bump_rate_counter(
        scope="whatsapp_inbound_admin_reply",
        key=ip,
        window=timedelta(minutes=1),
        limit=30,
        client=service_client.client,
    )
    if not allowed_ip:
        raise_rate_limited(
            retry_after=retry_ip,
            message_key="admin.support.whatsapp.errors.rateLimited",
            message="Too many WhatsApp replies",
        )

    allowed_actor, retry_actor = bump_rate_counter(
        scope="whatsapp_inbound_admin_reply",
        key=actor_id,
        window=timedelta(minutes=1),
        limit=20,
        client=service_client.client,
    )
    if not allowed_actor:
        raise_rate_limited(
            retry_after=retry_actor,
            message_key="admin.support.whatsapp.errors.rateLimited",
            message="Too many WhatsApp replies",
        )


@whatsapp_router.get("/conversations", response_model=list[ConversationOut])
def list_whatsapp_conversations(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(get_current_user)],
) -> list[ConversationOut]:
    _require_inbox_flag(service_client)
    rows = inbox.list_conversations(service_client.client)
    return [ConversationOut.model_validate(row) for row in rows]


@whatsapp_router.get("/messages", response_model=list[MessageOut])
def list_whatsapp_messages(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(get_current_user)],
    peer: Annotated[str, Query(min_length=3, max_length=32)],
) -> list[MessageOut]:
    _require_inbox_flag(service_client)
    rows = inbox.list_messages(service_client.client, peer_phone=peer)
    return [MessageOut.model_validate(row) for row in rows]


@whatsapp_router.post("/read", response_model=MarkReadResponse)
def mark_whatsapp_conversation_read(
    body: MarkReadRequest,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(get_current_user)],
) -> MarkReadResponse:
    _require_inbox_flag(service_client)
    marked = inbox.mark_conversation_read(service_client.client, peer_phone=body.peer_phone)
    return MarkReadResponse(marked=marked)


@whatsapp_router.post("/reply", response_model=ReplyResponse)
async def reply_whatsapp_conversation(
    body: ReplyRequest,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ReplyResponse:
    _require_inbox_flag(service_client)
    _rate_limit_reply(request, current_user.id, service_client)

    outbound_id = f"out-{body.message_id}"
    existing = (
        service_client.client.table(inbox.TABLE)
        .select("id")
        .eq("wa_message_id", outbound_id)
        .maybe_single()
        .execute()
    )
    data = getattr(existing, "data", None)
    if isinstance(data, dict):
        return ReplyResponse(id=body.message_id, cloud_api_message_id="deduped", deduped=True)

    stored = await inbox.send_admin_reply(
        service_client.client,
        peer_phone=body.peer_phone,
        body_text=body.body,
        admin_actor_id=current_user.id,
        outbound_wa_message_id=outbound_id,
    )
    row_id = stored.get("id")
    return ReplyResponse(
        id=UUID(str(row_id)) if row_id else body.message_id,
        cloud_api_message_id=str(stored.get("cloud_api_message_id", "")),
    )


admin_router.include_router(whatsapp_router)