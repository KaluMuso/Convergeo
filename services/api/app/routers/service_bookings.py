"""Appointment slot booking — available slots and request/confirm flow (no payment)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Any, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.deps import get_supabase_client
from app.schemas.base import StrictModel
from app.services.booking.flags import require_booking_slots_live
from app.services.booking.store import (
    BookingRequest,
    BookingRequestStatus,
    create_booking_request,
    list_available_slots,
    transition_booking_request,
)
from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, Field

router = APIRouter(tags=["service-slot-booking"])

_UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class SlotOut(StrictModel):
    start: str
    end: str


class SlotsResponse(StrictModel):
    items: list[SlotOut]


class CreateBookingRequestBody(StrictModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    slot_start: AwareDatetime
    slot_end: AwareDatetime
    package_id: str | None = Field(default=None, pattern=_UUID_PATTERN)
    staff_preference: str | None = Field(default=None, max_length=60)
    note: str | None = Field(default=None, max_length=2000)


class BookingRequestResponse(StrictModel):
    id: str
    service_id: str
    vendor_id: str
    status: BookingRequestStatus
    slot_start: str
    slot_end: str
    duration_min: int
    package_id: str | None = None
    staff_preference: str | None = None
    note: str | None = None
    expires_at: str
    created_at: str
    replayed: bool = False


def _to_response(req: BookingRequest) -> BookingRequestResponse:
    return BookingRequestResponse(
        id=req.id,
        service_id=req.service_id,
        vendor_id=req.vendor_id,
        status=req.status,
        slot_start=req.slot_start.isoformat(),
        slot_end=req.slot_end.isoformat(),
        duration_min=req.duration_min,
        package_id=req.package_id,
        staff_preference=req.staff_preference,
        note=req.note,
        expires_at=req.expires_at.isoformat(),
        created_at=req.created_at,
        replayed=req.replayed,
    )


def _rate_limit_create(request: Request, user_id: str, service_client: _ServiceRoleClient) -> None:
    ip = get_client_ip(request)
    allowed_ip, retry_ip = bump_rate_counter(
        scope="service_slot_booking_ip",
        key=ip,
        window=timedelta(minutes=1),
        limit=30,
        client=service_client.client,
    )
    if not allowed_ip:
        raise_rate_limited(
            retry_after=retry_ip,
            message_key="services.slotBooking.errors.rateLimited",
            message="Too many booking requests",
        )
    allowed_user, retry_user = bump_rate_counter(
        scope="service_slot_booking_user",
        key=user_id,
        window=timedelta(minutes=1),
        limit=15,
        client=service_client.client,
    )
    if not allowed_user:
        raise_rate_limited(
            retry_after=retry_user,
            message_key="services.slotBooking.errors.rateLimited",
            message="Too many booking requests",
        )


def _rate_limit_respond(user_id: str, service_client: _ServiceRoleClient) -> None:
    allowed, retry = bump_rate_counter(
        scope="service_slot_booking_respond",
        key=user_id,
        window=timedelta(minutes=1),
        limit=40,
        client=service_client.client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry,
            message_key="services.slotBooking.errors.rateLimited",
            message="Too many booking requests",
        )


@router.get("/services/{service_id}/booking-slots", response_model=SlotsResponse)
async def get_service_booking_slots(
    service_id: str,
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    package_id: Annotated[str | None, Query(pattern=_UUID_PATTERN)] = None,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
) -> SlotsResponse:
    require_booking_slots_live(service_client)
    slots = list_available_slots(
        service_id=service_id,
        package_id=package_id,
        from_date=from_date,
        to_date=to_date,
    )
    return SlotsResponse(
        items=[SlotOut(start=s.isoformat(), end=e.isoformat()) for s, e in slots]
    )


@router.post(
    "/services/{service_id}/booking-requests",
    response_model=BookingRequestResponse,
)
async def create_service_booking_request(
    service_id: str,
    body: CreateBookingRequestBody,
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> BookingRequestResponse:
    require_booking_slots_live(service_client)
    _rate_limit_create(request, current_user.id, service_client)
    created = create_booking_request(
        service_id=service_id,
        customer_id=current_user.id,
        idempotency_key=body.idempotency_key,
        slot_start=body.slot_start,
        slot_end=body.slot_end,
        package_id=body.package_id,
        staff_preference=body.staff_preference,
        note=body.note,
    )
    return _to_response(created)


@router.post(
    "/vendor/booking-requests/{booking_id}/confirm",
    response_model=BookingRequestResponse,
)
async def vendor_confirm_booking_request(
    booking_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> BookingRequestResponse:
    require_booking_slots_live(service_client)
    _rate_limit_respond(current_user.id, service_client)
    return _to_response(
        transition_booking_request(booking_id=booking_id, to="confirmed", actor_id=current_user.id)
    )


@router.post(
    "/vendor/booking-requests/{booking_id}/decline",
    response_model=BookingRequestResponse,
)
async def vendor_decline_booking_request(
    booking_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> BookingRequestResponse:
    require_booking_slots_live(service_client)
    _rate_limit_respond(current_user.id, service_client)
    return _to_response(
        transition_booking_request(booking_id=booking_id, to="declined", actor_id=current_user.id)
    )


@router.post(
    "/me/booking-requests/{booking_id}/cancel",
    response_model=BookingRequestResponse,
)
async def customer_cancel_booking_request(
    booking_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> BookingRequestResponse:
    require_booking_slots_live(service_client)
    _rate_limit_respond(current_user.id, service_client)
    return _to_response(
        transition_booking_request(booking_id=booking_id, to="cancelled", actor_id=current_user.id)
    )