"""Admin: record the hand refund for a return on a cash order (#1600)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_role
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.services.returns import hand_refund as hand_refund_service
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

return_hand_refunds_router = APIRouter(prefix="/returns", tags=["admin-returns"])


class ServiceRoleClient(Protocol):
    client: Any


class HandRefundQueueItem(BaseModel):
    id: str
    order_id: str
    customer_id: str
    item_title: str
    item_qty: int
    refund_ngwee: int
    created_at: str | None = None
    updated_at: str | None = None


class RecordHandRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_ngwee: int = Field(gt=0)
    reference: str = Field(min_length=1, max_length=120)
    refunded_on: date
    momo_number: str = Field(min_length=1, max_length=20)


class RecordHandRefundResponse(BaseModel):
    id: str
    status: str
    hand_refund_ngwee: int
    hand_refund_reference: str
    hand_refund_date: str
    hand_refund_msisdn: str
    hand_refund_recorded_by: str
    hand_refund_recorded_at: str


@return_hand_refunds_router.get("/hand-refunds", response_model=list[HandRefundQueueItem])
async def list_hand_refunds(
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[HandRefundQueueItem]:
    rows = hand_refund_service.list_awaiting_hand_refunds(service_client)
    return [HandRefundQueueItem(**row) for row in rows]


@return_hand_refunds_router.get("/failed-refunds", response_model=list[HandRefundQueueItem])
async def list_failed_refund_returns(
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[HandRefundQueueItem]:
    """Open returns on paid orders whose refund failed: close each with the cancel route."""
    rows = hand_refund_service.list_failed_refund_returns(service_client)
    return [HandRefundQueueItem(**row) for row in rows]


@return_hand_refunds_router.post(
    "/{return_id}/hand-refund", response_model=RecordHandRefundResponse
)
async def record_hand_refund(
    return_id: UUID,
    body: RecordHandRefundRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> RecordHandRefundResponse:
    recorded = hand_refund_service.record_hand_refund(
        service_client,
        return_id=str(return_id),
        amount_ngwee=body.amount_ngwee,
        reference=body.reference,
        refunded_on=body.refunded_on,
        momo_number=body.momo_number,
        admin_user_id=current_user.id,
        request_id=recorder.request_id,
    )
    # The audit row was written inside the money transaction (or by the original record,
    # for an identical repeat); this only tells the request-level audit check it exists.
    recorder.mark_recorded()
    return RecordHandRefundResponse(
        id=recorded.return_id,
        status=recorded.status,
        hand_refund_ngwee=recorded.amount_ngwee,
        hand_refund_reference=recorded.reference,
        hand_refund_date=recorded.refunded_on,
        hand_refund_msisdn=recorded.momo_number,
        hand_refund_recorded_by=recorded.recorded_by,
        hand_refund_recorded_at=recorded.recorded_at,
    )


class CancelHandRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)


class CancelHandRefundResponse(BaseModel):
    id: str
    status: str


@return_hand_refunds_router.post(
    "/{return_id}/cancel-hand-refund", response_model=CancelHandRefundResponse
)
async def cancel_hand_refund(
    return_id: UUID,
    body: CancelHandRefundRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CancelHandRefundResponse:
    hand_refund_service.cancel_hand_refund(
        service_client,
        return_id=str(return_id),
        reason=body.reason,
        admin_user_id=current_user.id,
        request_id=recorder.request_id,
    )
    recorder.mark_recorded()
    return CancelHandRefundResponse(id=str(return_id), status="rejected")


admin_router.include_router(return_hand_refunds_router)
