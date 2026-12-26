"""Admin binds or removes the WhatsApp number a shop may send commands from.

Full admins only: binding a number lets it act for the shop.
"""

from __future__ import annotations

import re
from typing import Annotated, Any
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.business.access import ServiceRoleClient
from app.services.whatsapp.bindings import bind_number, live_binding, revoke_number
from app.services.whatsapp.phones import e164, rows
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

numbers_router = APIRouter(prefix="/vendors", tags=["admin-vendors"])
shops_router = APIRouter(prefix="/whatsapp-shops", tags=["admin-vendors"])
SHOPS_PER_PAGE = 50


class WhatsAppNumberIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    phone: str = Field(min_length=9, max_length=20)


class WhatsAppNumberOut(BaseModel):
    vendor_id: UUID
    bound: bool
    phone_last4: str | None = None
    bound_at: str | None = None


class WhatsAppShopOut(BaseModel):
    vendor_id: UUID
    name: str
    # Only an open, approved shop can use WhatsApp. A closed one is listed so that its number
    # can be freed for another shop.
    open: bool
    owner_phone_last4: str | None = None
    bound: bool
    phone_last4: str | None = None
    bound_at: str | None = None
    # False when the owner's phone has changed: the shop cannot use the number any more.
    matches_owner: bool = False


class WhatsAppShopsOut(BaseModel):
    shops: list[WhatsAppShopOut]
    more: bool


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


def _found(client: Any, table: str, columns: str, key: str, ids: list[str]) -> dict[str, Any]:
    query = client.table(table).select(columns).in_(key, ids)
    if table == "whatsapp_vendor_numbers":
        query = query.is_("revoked_at", "null")
    return {str(row[key]): row for row in rows(query.execute())} if ids else {}


@shops_router.get("", response_model=WhatsAppShopsOut)
def list_whatsapp_shops(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    _user: Annotated[CurrentUser, Depends(require_role("admin"))],
    q: Annotated[str, Query(max_length=80)] = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> WhatsAppShopsOut:
    """Shops past the ID check, with the WhatsApp number each may use. Last four digits only."""
    client = service_client.client
    query = (
        client.table("vendors")
        .select("id, display_name, owner_user_id, status, kyc_tier")
        .neq("status", "pending_kyc")
    )
    # Characters with a meaning in the search pattern stand for any one character.
    if words := re.sub(r"[%*\\]", "_", q.strip()):
        query = query.ilike("display_name", f"%{words}%")
    start = (page - 1) * SHOPS_PER_PAGE
    ordered = query.order("display_name").order("id")
    found = rows(ordered.range(start, start + SHOPS_PER_PAGE).execute())
    shown = found[:SHOPS_PER_PAGE]
    numbers = _found(
        client,
        "whatsapp_vendor_numbers",
        "vendor_id, phone, bound_at",
        "vendor_id",
        [str(row["id"]) for row in shown],
    )
    owners = _found(
        client, "profiles", "id, phone", "id", [str(row["owner_user_id"]) for row in shown]
    )
    shops = []
    for row in shown:
        owner_phone = e164(str((owners.get(str(row["owner_user_id"])) or {}).get("phone") or ""))
        bound = numbers.get(str(row["id"]))
        shops.append(
            WhatsAppShopOut(
                **_out(UUID(str(row["id"])), bound).model_dump(),
                name=str(row.get("display_name") or ""),
                open=row.get("status") == "active" and int(row.get("kyc_tier") or 0) >= 1,
                owner_phone_last4=owner_phone[-4:] if owner_phone else None,
                matches_owner=bound is not None and str(bound.get("phone")) == owner_phone,
            )
        )
    return WhatsAppShopsOut(shops=shops, more=len(found) > SHOPS_PER_PAGE)


admin_router.include_router(numbers_router)
admin_router.include_router(shops_router)
