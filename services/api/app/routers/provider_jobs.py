"""What a provider sees of the jobs they won, and one job in full."""

from __future__ import annotations

from typing import Annotated, Any, Protocol
from uuid import UUID

from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.job_booking import JobAddressItem, address_item
from app.routers.quotes import (
    MatchedJobItem,
    _assert_provider_matched,
    _load_job,
    _rows,
    _serialize_quote_row,
    matched_job_item,
)
from app.routers.vendor_orders import _load_vendor_for_owner
from app.schemas.base import StrictModel
from app.services.rfq.booked_jobs import BookedJob, BookedJobStage, list_booked_jobs
from app.services.rfq.job_contacts import read_job_contacts
from app.services.rfq.matching import CategoryTree, load_category_tree, load_job_areas
from fastapi import APIRouter, Depends

router = APIRouter(prefix="/provider", tags=["provider-jobs"])


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class BookedJobItem(StrictModel):
    id: str
    order_id: str
    category: str
    category_label: str
    service_area: str | None
    description: str
    preferred_date: str | None
    total_ngwee: int
    stage: BookedJobStage
    since: str


class BookedJobsResponse(StrictModel):
    items: list[BookedJobItem]


class CustomerDetails(StrictModel):
    phone: str | None
    #: Missing until the customer picks one of their addresses.
    address: JobAddressItem | None


class ProviderJobResponse(StrictModel):
    job: MatchedJobItem
    #: Set once the customer has accepted this shop's price.
    booked: BookedJobItem | None = None
    #: Only the winning shop, and only while the job is paid for and not finished.
    customer: CustomerDetails | None = None


def _booked_item(job: BookedJob, tree: CategoryTree) -> BookedJobItem:
    return BookedJobItem(
        id=job.id,
        order_id=job.order_id,
        category=job.category,
        category_label=tree.label(job.category),
        service_area=job.service_area or None,
        description=job.description,
        preferred_date=job.preferred_date,
        total_ngwee=job.total_ngwee,
        stage=job.stage,
        since=job.since,
    )


@router.get("/booked-jobs", response_model=BookedJobsResponse)
def booked_jobs(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> BookedJobsResponse:
    """Jobs this shop won: open ones first, longest waiting on top, then finished ones."""
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    jobs = list_booked_jobs(vendor_id=str(vendor["id"]), include_completed=True)
    tree = load_category_tree(service_client.client) if jobs else CategoryTree()
    return BookedJobsResponse(items=[_booked_item(job, tree) for job in jobs])


@router.get("/jobs/{job_id}", response_model=ProviderJobResponse)
def provider_job(
    job_id: UUID,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> ProviderJobResponse:
    """One job, for a shop that priced it or won it, or matches it while it takes prices."""
    client, job_key = service_client.client, str(job_id)
    vendor_id = str(_load_vendor_for_owner(service_client, current_user.id)["id"])
    job = _load_job(client, job_key)
    quotes = _rows(
        client.table("job_quotes")
        .select("*")
        .eq("job_id", job_key)
        .eq("provider_vendor_id", vendor_id)
        .limit(1)
        .execute()
    )
    if not quotes:
        _assert_provider_matched(service_client, job=job, vendor_id=vendor_id)
        if job.get("status") not in ("open", "quoted"):
            raise AppError(
                code="not_found", message="This job no longer takes prices", http_status=404
            )
    booked = list_booked_jobs(vendor_id=vendor_id, job_id=job_key, include_completed=True)
    contacts = read_job_contacts(job_key) if booked else None
    tree = load_category_tree(client)
    return ProviderJobResponse(
        job=matched_job_item(
            job,
            area=load_job_areas(client, [job_key]).get(job_key, ""),
            label=tree.label(str(job.get("category", ""))),
            own_quote=_serialize_quote_row(quotes[0]) if quotes else None,
        ),
        booked=_booked_item(booked[0], tree) if booked else None,
        customer=CustomerDetails(
            phone=contacts.customer_phone, address=address_item(contacts.address)
        )
        if contacts
        else None,
    )
