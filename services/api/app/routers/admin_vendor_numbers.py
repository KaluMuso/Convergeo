"""Admin binds or removes the WhatsApp number a shop may send commands from.

Full admins only: binding a number lets it act for the shop.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.business.access import ServiceRoleClient
from app.services.whatsapp.bindings import bind_number, live_binding, revoke_number
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

numbers_router = APIRouter(prefix="/vendors", tags=["admin-vendors"])


class WhatsAppNumberIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    phone: str = Field(min_length=9, max_length=20)


class WhatsAppNumberOut(BaseModel):
    vendor_id: UUID
    bound: bool
    phone_last4: str | None = None
    bound_at: str | None = None


def _out(vendor_id: UUID, row: dict[str, Any] | None) -> WhatsAppNumberOut:
    if row is None:
        return WhatsAppNumberOut(vendor_id=vendor_id, bound=False)
    bound_at = row.get("bound_at")
    return WhatsAppNumberOut(
        vendor_id=vendor_id,
        bound=True,
        phone_last4=str(row.get("phone") or "")[-4:],
        bound_at=str(bound_at) if bound_at else None,
    )


def _audit_view(row: dict[str, Any] | None) -> dict[str, Any]:
    """The audit log keeps only the last four digits."""
    return {"bound": row is not None, "phone_last4": str(row["phone"])[-4:] if row else None}


@numbers_router.get("/{vendor_id}/whatsapp-number", response_model=WhatsAppNumberOut)
def get_whatsapp_number(
    vendor_id: UUID,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> WhatsAppNumberOut:
    return _out(vendor_id, live_binding(service_client.client, str(vendor_id)))


@numbers_router.put("/{vendor_id}/whatsapp-number", response_model=WhatsAppNumberOut)
def put_whatsapp_number(
    vendor_id: UUID,
    body: WhatsAppNumberIn,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> WhatsAppNumberOut:
    client = service_client.client
    before = live_binding(client, str(vendor_id))
    row = bind_number(client, vendor_id=str(vendor_id), phone=body.phone, admin_id=user.id)
    recorder.record(
        action="admin.vendors.bind_whatsapp_number",
        entity_type="vendor",
        entity_id=vendor_id,
        before=_audit_view(before),
        after=_audit_view(row),
    )
    return _out(vendor_id, row)


@numbers_router.delete("/{vendor_id}/whatsapp-number", response_model=WhatsAppNumberOut)
def delete_whatsapp_number(
    vendor_id: UUID,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> WhatsAppNumberOut:
    client = service_client.client
    before = live_binding(client, str(vendor_id))
    if before is None:
        raise AppError(code="not_found", message="No number is bound", http_status=404)
    revoke_number(client, str(vendor_id), reason="admin_removed")
    recorder.record(
        action="admin.vendors.remove_whatsapp_number",
        entity_type="vendor",
        entity_id=vendor_id,
        before=_audit_view(before),
        after=_audit_view(None),
    )
    return _out(vendor_id, None)


admin_router.include_router(numbers_router)
