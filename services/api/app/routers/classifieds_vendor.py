"""Vendor classified listing create/edit/publish/renew (flag ``classifieds_live``)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.core.ratelimit_policies import POLICIES, RateLimitPolicy, route_id
from app.deps import get_supabase_client
from app.errors import AppError
from app.media.authz import VendorScope, require_vendor_scope
from app.schemas.base import StrictModel
from app.services.classifieds.errors import map_classifieds_rpc_error
from app.services.classifieds.flag import require_classifieds_live
from app.services.classifieds.schemas import ClassifiedListingWrite, ClassifiedVehicleWrite
from app.services.classifieds.serialize import public_listing_row
from fastapi import APIRouter, Depends
from postgrest.exceptions import APIError
from pydantic import Field, TypeAdapter

router = APIRouter(prefix="/vendor/classifieds", tags=["classifieds-vendor"])

WRITE_POLICY: RateLimitPolicy = RateLimitPolicy(
    scope="classifieds_write_user", limit=60, window=timedelta(minutes=1)
)

for _method, _path in (
    ("POST", "/vendor/classifieds"),
    ("PUT", "/vendor/classifieds/{listing_id}"),
    ("POST", "/vendor/classifieds/{listing_id}/publish"),
    ("POST", "/vendor/classifieds/{listing_id}/renew"),
    ("POST", "/vendor/classifieds/enquiries/{enquiry_id}/reply"),
):
    POLICIES.setdefault(route_id(_method, _path), WRITE_POLICY)

_LISTING_ADAPTER: TypeAdapter[ClassifiedListingWrite] = TypeAdapter(ClassifiedListingWrite)

_LISTING_SELECT = (
    "id,vendor_id,listing_kind,status,title,description,price_ngwee,"
    "province,district,landmark,lat,lng,details,published_at,expires_at,created_at,updated_at"
)


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class VendorClassifiedResponse(StrictModel):
    id: str
    vendor_id: str
    listing_kind: str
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


class PublishResponse(StrictModel):
    status: Literal["live"]


class RenewResponse(StrictModel):
    expires_at: str


class ReplyEnquiryRequest(StrictModel):
    message: str = Field(min_length=1, max_length=2000)


class ReplyEnquiryResponse(StrictModel):
    seller_phone_e164: str


def _rate_limit_vendor(user_id: str, service_client: _ServiceRoleClient) -> None:
    allowed, retry = bump_rate_counter(
        scope=WRITE_POLICY.scope,
        key=user_id,
        window=WRITE_POLICY.window,
        limit=WRITE_POLICY.limit,
        client=service_client.client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry,
            message_key="classifieds.errors.rateLimited",
            message="Too many classifieds requests",
        )


def _load_listing(
    service_client: _ServiceRoleClient,
    listing_id: str,
    vendor_id: str,
) -> dict[str, Any]:
    res = (
        service_client.client.table("classified_listings")
        .select(_LISTING_SELECT)
        .eq("id", listing_id)
        .eq("vendor_id", vendor_id)
        .maybe_single()
        .execute()
    )
    data = getattr(res, "data", None)
    if not isinstance(data, dict):
        raise AppError(
            code="not_found",
            message="Listing not found",
            http_status=404,
            details={"message_key": "classifieds.errors.notFound"},
        )
    return data


def _upsert(
    service_client: _ServiceRoleClient,
    *,
    listing_id: str | None,
    vendor_id: str,
    actor_id: str,
    payload: ClassifiedListingWrite,
) -> str:
    details = payload.details.model_dump(mode="json")
    if isinstance(payload, ClassifiedVehicleWrite) and not details.get("logbook_held"):
        raise AppError(
            code="logbook_required",
            message="Vehicles cannot be published without a held logbook",
            http_status=422,
            details={"message_key": "classifieds.errors.logbookRequired"},
        )
    params = {
        "p_listing_id": listing_id,
        "p_vendor_id": vendor_id,
        "p_actor": actor_id,
        "p_kind": payload.listing_kind,
        "p_title": payload.title,
        "p_description": payload.description,
        "p_price_ngwee": payload.price_ngwee,
        "p_province": payload.province,
        "p_district": payload.district,
        "p_landmark": payload.landmark,
        "p_lat": payload.lat,
        "p_lng": payload.lng,
        "p_details": details,
        "p_seller_phone_e164": payload.seller_phone_e164,
    }
    try:
        result = service_client.client.rpc("classified_upsert_listing", params).execute()
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    new_id = result.data
    if not new_id:
        raise AppError(
            code="classifieds_error",
            message="Save failed",
            http_status=400,
            details={"message_key": "classifieds.errors.generic"},
        )
    return str(new_id)


@router.post("", response_model=VendorClassifiedResponse)
async def create_classified_listing(
    body: dict[str, Any],
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> VendorClassifiedResponse:
    require_classifieds_live(service_client)
    _rate_limit_vendor(current_user.id, service_client)
    payload = _LISTING_ADAPTER.validate_python(body)
    listing_id = _upsert(
        service_client,
        listing_id=None,
        vendor_id=scope.vendor_id,
        actor_id=current_user.id,
        payload=payload,
    )
    row = _load_listing(service_client, listing_id, scope.vendor_id)
    return VendorClassifiedResponse.model_validate(public_listing_row(row))


@router.put("/{listing_id}", response_model=VendorClassifiedResponse)
async def update_classified_listing(
    listing_id: str,
    body: dict[str, Any],
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> VendorClassifiedResponse:
    require_classifieds_live(service_client)
    _rate_limit_vendor(current_user.id, service_client)
    payload = _LISTING_ADAPTER.validate_python(body)
    saved_id = _upsert(
        service_client,
        listing_id=listing_id,
        vendor_id=scope.vendor_id,
        actor_id=current_user.id,
        payload=payload,
    )
    row = _load_listing(service_client, saved_id, scope.vendor_id)
    return VendorClassifiedResponse.model_validate(public_listing_row(row))


@router.post("/{listing_id}/publish", response_model=PublishResponse)
async def publish_classified_listing(
    listing_id: str,
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> PublishResponse:
    require_classifieds_live(service_client)
    _rate_limit_vendor(current_user.id, service_client)
    row = _load_listing(service_client, listing_id, scope.vendor_id)
    if row.get("listing_kind") == "vehicle":
        details = row.get("details") or {}
        if not details.get("logbook_held"):
            raise AppError(
                code="logbook_required",
                message="Vehicles cannot be published without a held logbook",
                http_status=422,
                details={"message_key": "classifieds.errors.logbookRequired"},
            )
    try:
        service_client.client.rpc(
            "classified_transition_listing",
            {
                "p_listing_id": listing_id,
                "p_to": "live",
                "p_actor": current_user.id,
            },
        ).execute()
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    return PublishResponse(status="live")


@router.post("/{listing_id}/renew", response_model=RenewResponse)
async def renew_classified_listing(
    listing_id: str,
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> RenewResponse:
    require_classifieds_live(service_client)
    _rate_limit_vendor(current_user.id, service_client)
    try:
        result = (
            service_client.client.rpc(
                "classified_renew_listing",
                {"p_listing_id": listing_id, "p_actor": current_user.id},
            ).execute()
        )
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    expires_at = result.data
    if not expires_at:
        raise AppError(
            code="classifieds_error",
            message="Renew failed",
            http_status=400,
            details={"message_key": "classifieds.errors.generic"},
        )
    return RenewResponse(expires_at=str(expires_at))


@router.post("/enquiries/{enquiry_id}/reply", response_model=ReplyEnquiryResponse)
async def reply_classified_enquiry(
    enquiry_id: str,
    body: ReplyEnquiryRequest,
    scope: Annotated[VendorScope, Depends(require_vendor_scope)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> ReplyEnquiryResponse:
    require_classifieds_live(service_client)
    _rate_limit_vendor(current_user.id, service_client)
    try:
        result = (
            service_client.client.rpc(
                "classified_reply_enquiry",
                {
                    "p_enquiry_id": enquiry_id,
                    "p_actor": current_user.id,
                    "p_reply": body.message,
                },
            ).execute()
        )
    except APIError as exc:
        raise map_classifieds_rpc_error(exc) from exc
    phone = result.data
    if not isinstance(phone, str):
        raise AppError(
            code="classifieds_error",
            message="Reply failed",
            http_status=400,
            details={"message_key": "classifieds.errors.generic"},
        )
    return ReplyEnquiryResponse(seller_phone_e164=phone)