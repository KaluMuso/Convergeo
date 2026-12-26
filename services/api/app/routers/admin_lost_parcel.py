"""Admin: pay a shop for a parcel lost or damaged with the rider (flag, default off).

Full admins only: this spends Convergeo's own money, so the finance permission isn't enough.
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from app.core.admin_audit import (
    AdminAuditedRoute,
    AdminAuditRecorder,
    get_admin_audit_recorder,
)
from app.core.auth import CurrentUser, require_role
from app.routers.admin_base import router as admin_router
from app.schemas.base import StrictModel
from app.services.dispatch.lost_parcel import check_lost_parcel, pay_lost_parcel
from fastapi import APIRouter, Depends
from pydantic import Field

lost_parcel_router = APIRouter(
    prefix="/orders",
    tags=["admin-orders"],
    route_class=AdminAuditedRoute,
)


class LostParcelCheckOut(StrictModel):
    order_id: str
    #: Why the shop can't be paid now; null when it can.
    problem: str | None
    item_ngwee: int
    cap_ngwee: int
    pay_ngwee: int
    #: Why the last delivery failed. "customer_refused" usually means the goods came back.
    failure_code: str | None
    failure_reason: str | None


class LostParcelPayIn(StrictModel):
    reason: Literal["lost", "damaged"]
    #: The amount the admin saw; refused if the rule now gives another one.
    amount_ngwee: int = Field(gt=0, le=1_000_000_000)
    note: str = Field(min_length=10, max_length=500)
    #: A failed delivery isn't always a lost one, so the admin must say so each time.
    shop_did_not_get_goods_back: Literal[True]


class LostParcelPayOut(StrictModel):
    order_id: str
    reason: str
    paid_ngwee: int
    item_ngwee: int
    recorded_at: str


@lost_parcel_router.get("/{order_id}/lost-parcel-payment", response_model=LostParcelCheckOut)
def preview_lost_parcel_payment(
    order_id: UUID,
    _user: Annotated[CurrentUser, Depends(require_role("admin"))],
) -> LostParcelCheckOut:
    check = check_lost_parcel(str(order_id))
    return LostParcelCheckOut(
        order_id=check.order_id,
        problem=check.problem,
        item_ngwee=check.item_ngwee,
        cap_ngwee=check.cap_ngwee,
        pay_ngwee=check.pay_ngwee,
        failure_code=check.failure_code,
        failure_reason=check.failure_reason,
    )


@lost_parcel_router.post("/{order_id}/lost-parcel-payment", response_model=LostParcelPayOut)
def record_lost_parcel_payment(
    order_id: UUID,
    body: LostParcelPayIn,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> LostParcelPayOut:
    paid = pay_lost_parcel(
        order_id=str(order_id),
        reason=body.reason,
        amount_ngwee=body.amount_ngwee,
        note=body.note,
        admin_user_id=user.id,
        superadmin="superadmin" in user.roles,
        request_id=recorder.request_id,
    )
    # The audit row was written in the money transaction (by the first request, on a repeat).
    recorder.mark_recorded()
    return LostParcelPayOut(
        order_id=paid.order_id,
        reason=paid.reason,
        paid_ngwee=paid.paid_ngwee,
        item_ngwee=paid.item_ngwee,
        recorded_at=paid.recorded_at,
    )


admin_router.include_router(lost_parcel_router)
