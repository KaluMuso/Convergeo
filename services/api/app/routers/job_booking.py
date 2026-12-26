"""A customer's booked job: how far it is, the provider's phone, and where the work is."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.jobs import _assert_owner, _load_job, _ServiceRoleClient
from app.schemas.base import StrictModel
from app.services.rfq.booked_jobs import BookedJobStage, list_booked_jobs
from app.services.rfq.job_contacts import (
    JobAddress,
    JobContacts,
    read_job_contacts,
    set_job_address,
)
from fastapi import APIRouter, Depends
from pydantic import Field

router = APIRouter(
    prefix="/jobs", tags=["job-booking"], dependencies=[Depends(enforce_registered_policy)]
)


class JobAddressItem(StrictModel):
    landmark: str
    area: str | None
    lat: float | None
    lng: float | None


class JobBookingResponse(StrictModel):
    stage: BookedJobStage
    since: str
    provider_name: str
    #: Only while the job is paid for and not finished; see ``read_job_contacts``.
    provider_phone: str | None = None
    address: JobAddressItem | None = None


class SetJobAddressRequest(StrictModel):
    # JSON carries the id as text, which strict mode would refuse.
    address_id: UUID = Field(strict=False)


def address_item(address: JobAddress | None) -> JobAddressItem | None:
    if address is None:
        return None
    return JobAddressItem(
        landmark=address.landmark, area=address.area, lat=address.lat, lng=address.lng
    )


def _booking(job_id: str) -> JobBookingResponse:
    booked = list_booked_jobs(job_id=job_id, include_completed=True)
    if not booked:
        raise AppError(code="service.not_booked", message="This job is not booked", http_status=404)
    contacts: JobContacts | None = read_job_contacts(job_id)
    return JobBookingResponse(
        stage=booked[0].stage,
        since=booked[0].since,
        provider_name=booked[0].vendor_name,
        provider_phone=contacts.provider_phone if contacts else None,
        address=address_item(contacts.address) if contacts else None,
    )


@router.get("/{job_id}/booking", response_model=JobBookingResponse)
def job_booking(
    job_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> JobBookingResponse:
    _assert_owner(_load_job(service_client.client, str(job_id)), current_user.id)
    return _booking(str(job_id))


@router.put("/{job_id}/address", response_model=JobBookingResponse)
def put_job_address(
    job_id: UUID,
    body: SetJobAddressRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> JobBookingResponse:
    """Say where the work is. The provider sees it once the job is paid for."""
    _assert_owner(_load_job(service_client.client, str(job_id)), current_user.id)
    outcome = set_job_address(
        job_id=str(job_id), customer_id=current_user.id, address_id=str(body.address_id)
    )
    if outcome == "no_address":
        raise AppError(
            code="not_found", message="Choose one of your saved addresses", http_status=404
        )
    if outcome == "no_job":
        raise AppError(
            code="conflict",
            message="The address can only change while the job is running",
            http_status=409,
        )
    return _booking(str(job_id))
