"""Public classifieds browse/search and buyer actions (flag ``classifieds_live``)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.core.ratelimit_policies import POLICIES, RateLimitPolicy, route_id
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.classifieds.errors import map_classifieds_rpc_error
from app.services.classifieds.flag import require_classifieds_live
from app.services.classifieds.serialize import public_listing_row, scrub_phones_from_value
from app.services.moderation.contact_strip import strip_contacts
from fastapi import APIRouter, Depends, Query, Request
from postgrest.exceptions import APIError
from pydantic import Field

router = APIRouter(prefix="/classifieds", tags=["classifieds"])

ListingKind = Literal["property", "rental", "vehicle", "land_commercial"]

BROWSE_POLICY: RateLimitPolicy = RateLimitPolicy(
    scope="classifieds_browse_ip", limit=120, window=timedelta(minutes=1)
)
ENQUIRY_POLICY: RateLimitPolicy = RateLimitPolicy(
    scope="classifieds_enquiry_user", limit=30, window=timedelta(hours=1)
)
REPORT_POLICY: RateLimitPolicy = RateLimitPolicy(
    scope="classifieds_report_user", limit=20, window=timedelta(hours=1)
)

for _method, _path in (
    ("GET", "/classifieds"),
    ("GET", "/classifieds/{listing_id}"),
):
    POLICIES.setdefault(route_id(_method, _path), BROWSE_POLICY)
POLICIES.setdefault(route_id("POST", "/classifieds/{listing_id}/enquiries"), ENQUIRY_POLICY)
POLICIES.setdefault(route_id("POST", "/classifieds/{listing_id}/viewings"), ENQUIRY_POLICY)
POLICIES.setdefault(route_id("POST", "/classifieds/{listing_id}/reports"), REPORT_POLICY)

_LISTING_SELECT = (
    "id,vendor_id,listing_kind,status,title,description,price_ngwee,"
    "province,district,landmark,lat,lng,details,published_at,expires_at,created_at,updated_at"
)


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


def _rate_limit_ip(request: Request, service_client: _ServiceRoleClient) -> None:
    allowed, retry = bump_rate_counter(
        scope=BROWSE_POLICY.scope,
        key=get_client_ip(request),
        window=BROWSE_POLICY.window,
        limit=BROWSE_POLICY.limit,
        client=service_client.client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry,
            message_key="classifieds.errors.rateLimited",
            message="Too many classifieds requests",
        )


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _live_filter(query: Any) -> Any:
    now = datetime.now(UTC).isoformat()
    return (
        query.eq("status", "live")
        .gt("expires_at", now)
    )


class ClassifiedListingPublic(StrictModel):
    id: str
    vendor_id: str
    listing_kind: ListingKind
    status: str
    title: str
    description: str
    price_ngwee: int
    province: str | None = None
    district: str | None = None
    landmark: str | None = None
    lat: float | None = None
    lng: float | None = None
    details: dict[str, Any]
    published_at: str | None = None
    expires_at: str | None = None
    created_at: str
    updated_at: str


class ClassifiedListResponse(StrictModel):
    items: list[ClassifiedListingPublic]
    next_cursor: str | None = None


class EnquiryCreateRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)


class EnquiryCreateResponse(StrictModel):
    id: str


class ViewingCreateRequest(StrictModel):
    preferred_at: datetime
    note: str | None = Field(default=None, max_length=500)


class ViewingCreateResponse(StrictModel):
    id: str


class ReportCreateRequest(StrictModel):
    reason: str = Field(min_length=3, max_length=500)


class ReportCreateResponse(StrictModel):
    report_count: int


@router.get("", response_model=ClassifiedListResponse)
async def browse_classifieds(
    request: Request,
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
    kind: ListingKind | None = None,
    q: str | None = Query(default=None, max_length=120),
    cursor: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=50),
) -> ClassifiedListResponse:
    require_classifieds_live(service_client)
    _rate_limit_ip(request, service_client)
    query = _live_filter(
        service_client.client.table("classified_listings").select(_LISTING_SELECT)
    )
    if kind is not None:
        query = query.eq("listing_kind", kind)
    if q:
        query = query.text_search("search_vector", q, config="simple")
    if cursor:
        query = query.lt("published_at", cursor)
    query = query.order("published_at", desc=True).limit(limit + 1)
    rows = _rows(query.execute())
    next_cursor: str | None = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = str(rows[-1].get("published_at"))
    items = [
        ClassifiedListingPublic.model_validate(public_listing_row(row)) for row in rows
    ]
    return ClassifiedListResponse(items=items, next_cursor=next_cursor)


@router.get("/{listing_id}", response_model=ClassifiedListingPublic)
async def get_classified_listing(
    listing_id: str,
    request: Request,
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> ClassifiedListingPublic:
    require_classifieds_live(service_client)
    _rate_limit_ip(request, service_client)
    row = (
        _live_filter(
            service_client.client.table("classified_listings")
            .select(_LISTING_SELECT)
            .eq("id", listing_id)
        )
        .maybe_single()
        .execute()
    )
    data = getattr(row, "data", None)
    if not isinstance(data, dict):
        raise AppError(
            code="not_found",
            message="Listing not found",
            http_status=404,
            details={"message_key": "classifieds.errors.notFound"},
        )
    return ClassifiedListingPublic.model_validate(public_listing_row(data))


def _reject_scam_message(message: str) -> None:
    if strip_contacts(message).hit_count > 0:
        raise AppError(
            code="contact_in_message",
            message="Remove phone numbers and contact links from your first message",
            http_status=422,
            details={"message_key": "classifieds.errors.contactInMessage"},
        )


def _rate_limit_user(
    user_id: str,
    policy: RateLimitPolicy,
    service_client: _ServiceRoleClient,
) -> None:
    allowed, retry = bump_rate_counter(
        scope=policy.scope,
        key=user_id,
        window=policy.window,
        limit=policy.limit,
        client=service_client.client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry,
            message_key="classifieds.errors.rateLimited",
            message="Too many classifieds requests",
        )


@router.post("/{listing_id}/enquiries", response_model=EnquiryCreateResponse)
async def create_classified_enquiry(
    listing_id: str,
    body: EnquiryCreateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> EnquiryCreateResponse:
    require_classifieds_live(service_client)
    _rate_limit_user(current_user.id, ENQUIRY_POLICY, service_client)
    _reject_scam_message(body.message)
    try:
        result = (
            service_client.client.rpc(
                "classified_create_enquiry",
                {
                    "p_listing_id": listing_id,
                    "p_customer_id": current_user.id,
                    "p_message": body.message,
                },
            )
            .execute()
        )
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    enquiry_id = result.data
    if not enquiry_id:
        raise AppError(
            code="classifieds_error",
            message="Enquiry failed",
            http_status=400,
            details={"message_key": "classifieds.errors.generic"},
        )
    return EnquiryCreateResponse(id=str(enquiry_id))


@router.post("/{listing_id}/viewings", response_model=ViewingCreateResponse)
async def create_classified_viewing(
    listing_id: str,
    body: ViewingCreateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> ViewingCreateResponse:
    require_classifieds_live(service_client)
    _rate_limit_user(current_user.id, ENQUIRY_POLICY, service_client)
    if body.preferred_at.astimezone(UTC) < datetime.now(UTC):
        raise AppError(
            code="invalid_time",
            message="Preferred viewing time must be in the future",
            http_status=422,
            details={"message_key": "classifieds.errors.pastViewingTime"},
        )
    try:
        result = (
            service_client.client.rpc(
                "classified_create_viewing",
                {
                    "p_listing_id": listing_id,
                    "p_customer_id": current_user.id,
                    "p_preferred_at": body.preferred_at.astimezone(UTC).isoformat(),
                    "p_note": body.note,
                },
            )
            .execute()
        )
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    viewing_id = result.data
    return ViewingCreateResponse(id=str(viewing_id))


@router.post("/{listing_id}/reports", response_model=ReportCreateResponse)
async def report_classified_listing(
    listing_id: str,
    body: ReportCreateRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> ReportCreateResponse:
    require_classifieds_live(service_client)
    _rate_limit_user(current_user.id, REPORT_POLICY, service_client)
    try:
        result = (
            service_client.client.rpc(
                "classified_report_listing",
                {
                    "p_listing_id": listing_id,
                    "p_reporter_id": current_user.id,
                    "p_reason": body.reason,
                },
            )
            .execute()
        )
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    return ReportCreateResponse(report_count=int(result.data or 0))


def public_payload_snapshot() -> dict[str, Any]:
    """Stable sample for tests — must not include phone-shaped fields."""
    sample = ClassifiedListingPublic(
        id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        vendor_id="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        listing_kind="vehicle",
        status="live",
        title="Toyota Corolla",
        description="One owner",
        price_ngwee=85000000,
        details={"make": "Toyota", "logbook_held": True},
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    ).model_dump(mode="json")
    return scrub_phones_from_value(sample)