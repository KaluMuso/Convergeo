"""Admin: record that a cash order's customer did not answer, or undo a wrong confirmation."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.services.orders.cod_phone_calls import (
    NO_ANSWER_ACTION,
    UNDO_ACTION,
    check_no_answer_can_be_recorded,
    load_no_answer_calls,
    undo_cod_phone_confirm,
)
from fastapi import APIRouter, Depends
from pydantic import BaseModel

router = APIRouter(
    prefix="/admin/orders",
    tags=["admin-cod"],
    dependencies=[Depends(require_role("admin")), Depends(enforce_registered_policy)],
)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class CodPhoneCallsOut(BaseModel):
    no_answer_count: int
    last_no_answer_at: datetime | None = None


class CodPhoneUndoOut(BaseModel):
    order_id: UUID
    undone: bool


def _calls(service: ServiceRoleClient, order_id: UUID) -> CodPhoneCallsOut:
    count, last_at = load_no_answer_calls(service, order_id=str(order_id))
    return CodPhoneCallsOut.model_validate({"no_answer_count": count, "last_no_answer_at": last_at})


@router.get("/{order_id}/cod/phone-calls", response_model=CodPhoneCallsOut)
def cod_phone_calls(
    order_id: UUID,
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CodPhoneCallsOut:
    return _calls(service, order_id)


@router.post("/{order_id}/cod/phone-no-answer", response_model=CodPhoneCallsOut)
def record_cod_phone_no_answer(
    order_id: UUID,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodPhoneCallsOut:
    check_no_answer_can_be_recorded(
        service, order_id=str(order_id), actor_id=user.id, actor_roles=user.roles
    )
    recorder.record(
        action=NO_ANSWER_ACTION,
        entity_type="order",
        entity_id=order_id,
        before=None,
        after={"answered": False},
    )
    return _calls(service, order_id)


@router.post("/{order_id}/cod/undo-confirm-phone", response_model=CodPhoneUndoOut)
def undo_cod_phone_confirmation(
    order_id: UUID,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CodPhoneUndoOut:
    before = undo_cod_phone_confirm(
        service,
        order_id=str(order_id),
        actor_id=user.id,
        actor_roles=user.roles,
        request_id=recorder.request_id,
    )
    if before is None:
        # Nothing was changed. An undo writes its own audit line in the same transaction.
        recorder.record(
            action=UNDO_ACTION,
            entity_type="order",
            entity_id=order_id,
            before=None,
            after={"cod_phone_confirmed_at": None, "undone": False},
        )
    return CodPhoneUndoOut(order_id=order_id, undone=before is not None)
