from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.ai_media.marker import is_illustration
from app.services.ai_media.photo_listing import own_upload_public_id
from app.services.branches.context import scope_owner_vendor_query
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.vendor_plans.canonical_photos import find_duplicate, normalize_sha256
from app.services.vendor_plans.resolver import resolve_effective_plan, shared_photos_enabled
from app.settings import get_settings
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator

router = APIRouter(
    prefix="/vendor/listings",
    tags=["listing-images"],
    dependencies=[Depends(enforce_registered_policy)],
)
MAX_IMAGES_PER_LISTING = 8
EDITABLE_LISTING_STATUSES = frozenset({"draft", "active", "paused"})


class ListingImageResponse(BaseModel):
    id: str
    listing_id: str
    cloudinary_public_id: str
    position: int


class AttachImageRequest(BaseModel):
    cloudinary_public_id: str = Field(min_length=1, max_length=500)
    position: int | None = Field(default=None, ge=1, le=MAX_IMAGES_PER_LISTING)
    # sha256 of the uploaded bytes (vendor app, WebCrypto). Recorded only while
    # `shared_canonical_photos` is on; used for scoped dedup, never trusted as
    # proof of content across vendors (see services/vendor_plans/canonical_photos).
    content_sha256: str | None = Field(default=None, min_length=64, max_length=64)

    @field_validator("content_sha256")
    @classmethod
    def validate_sha256(cls, value: str | None) -> str | None:
        return normalize_sha256(value) if value is not None else None

    @field_validator("cloudinary_public_id")
    @classmethod
    def validate_public_id(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("cloudinary_public_id must not be empty")
        if ".." in trimmed or trimmed.startswith("/"):
            raise ValueError("cloudinary_public_id is invalid")
        return trimmed


class DedupCheckResponse(BaseModel):
    enabled: bool
    match: Literal["none", "listing", "own", "canonical"]
    cloudinary_public_id: str | None = None


class ReorderImagesRequest(BaseModel):
    image_ids: list[str] = Field(min_length=1, max_length=MAX_IMAGES_PER_LISTING)

    @field_validator("image_ids")
    @classmethod
    def validate_unique_ids(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("image_ids must be unique")
        return value


def _parse_uuid(value: str, *, field_name: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise AppError(
            code="validation_error",
            message=f"Invalid {field_name}",
            http_status=400,
            details={field_name: value},
        ) from exc


def _load_vendor_for_owner(
    service_client: ServiceRoleClient,
    owner_user_id: str,
) -> dict[str, Any]:
    response = (
        scope_owner_vendor_query(
            service_client.client.table("vendors")
            .select("id, owner_user_id, status")
            .eq("owner_user_id", owner_user_id)
        )
        .maybe_single()
        .execute()
    )
    if response is None:
        raise AppError(
            code="internal_error",
            message="Vendor lookup failed",
            http_status=500,
        )

    data = response.data
    row: dict[str, Any] | None
    if isinstance(data, dict):
        row = data
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
    else:
        row = None

    if row is None:
        raise AppError(
            code="forbidden",
            message="Authenticated user does not own a vendor profile",
            http_status=403,
            details={"message_key": "vendor.errors.not_found"},
        )
    return row


def _load_listing(
    service_client: ServiceRoleClient,
    listing_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("vendor_listings")
        .select("id, vendor_id, status, product_id")
        .eq("id", listing_id)
        .maybe_single()
        .execute()
    )
    if response is None:
        raise AppError(
            code="internal_error",
            message="Listing lookup failed",
            http_status=500,
        )

    data = response.data
    row: dict[str, Any] | None
    if isinstance(data, dict):
        row = data
    elif isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
    else:
        row = None

    if row is None:
        raise AppError(
            code="not_found",
            message="Listing not found",
            http_status=404,
            details={"listing_id": listing_id},
        )
    return row


def _assert_listing_owned_by_vendor(
    listing: dict[str, Any],
    vendor_id: str,
    *,
    listing_id: str,
) -> None:
    if str(listing.get("vendor_id")) != vendor_id:
        raise AppError(
            code="forbidden",
            message="Listing does not belong to the authenticated vendor",
            http_status=403,
            details={"listing_id": listing_id, "vendor_id": vendor_id},
        )


def _assert_listing_editable(listing: dict[str, Any], *, listing_id: str) -> None:
    status = str(listing.get("status", ""))
    if status not in EDITABLE_LISTING_STATUSES:
        raise AppError(
            code="listing_not_editable",
            message="Listing status does not allow image changes",
            http_status=409,
            details={"listing_id": listing_id, "status": status},
        )


def _list_images(
    service_client: ServiceRoleClient,
    listing_id: str,
) -> list[dict[str, Any]]:
    response = (
        service_client.client.table("listing_images")
        .select("id, listing_id, cloudinary_public_id, position, content_sha256")
        .eq("listing_id", listing_id)
        .order("position")
        .execute()
    )
    data = response.data if response is not None else []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _next_position(images: list[dict[str, Any]]) -> int:
    if not images:
        return 1
    return max(int(row.get("position", 0)) for row in images) + 1


def _enforce_image_cap(
    images: list[dict[str, Any]],
    *,
    listing_id: str,
    max_images: int = MAX_IMAGES_PER_LISTING,
) -> None:
    if len(images) >= max_images:
        plan_limited = max_images < MAX_IMAGES_PER_LISTING
        raise AppError(
            code="image_limit_reached",
            message=f"A listing cannot have more than {max_images} images",
            http_status=400,
            details={
                "listing_id": listing_id,
                "max_images": max_images,
                "upgrade_available": plan_limited,
                "message_key": (
                    "vendor.plans.photoLimitReached"
                    if plan_limited
                    else "vendor.listings.images.limit_reached"
                ),
            },
        )


def _refuse_illustration_as_photo(*, listing_id: str, reason: str) -> AppError:
    """An AI illustration is never the product photo: refuse changes that would make it one."""
    return AppError(
        code="illustration_not_a_photo",
        message="An illustration cannot be the product photo",
        http_status=409,
        details={
            "listing_id": listing_id,
            "reason": reason,
            "message_key": "vendor.listings.images.illustration.notAPhoto",
        },
    )


def _public_id(row: dict[str, Any]) -> str:
    return str(row.get("cloudinary_public_id", ""))


def _require_own_photo(client: Any, *, public_id: str, vendor_id: str) -> None:
    """A shop attaches files from its own upload folder, or photos it already uses."""
    try:
        own_upload_public_id(public_id, vendor_id, get_settings().cloudinary_folder_prefix)
        return
    except AppError:
        pass  # Not a new upload: allowed only when one of the shop's listings has it.
    response = (
        client.table("listing_images")
        .select("cloudinary_public_id, vendor_listings!inner(vendor_id)")
        .eq("cloudinary_public_id", public_id)
        .eq("vendor_listings.vendor_id", vendor_id)
        .limit(1)
        .execute()
    )
    if getattr(response, "data", None):
        return
    raise AppError(
        code="image_not_yours",
        message="Upload the photo again, then add it",
        http_status=403,
        details={"message_key": "vendor.listings.images.uploadFailed"},
    )


def _serialize_image(row: dict[str, Any]) -> ListingImageResponse:
    return ListingImageResponse(
        id=str(row["id"]),
        listing_id=str(row["listing_id"]),
        cloudinary_public_id=str(row["cloudinary_public_id"]),
        position=int(row["position"]),
    )


async def _require_owned_listing(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> tuple[dict[str, Any], dict[str, Any]]:
    parsed_listing_id = _parse_uuid(listing_id, field_name="listing_id")
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, parsed_listing_id)
    _assert_listing_owned_by_vendor(
        listing,
        str(vendor["id"]),
        listing_id=parsed_listing_id,
    )
    _assert_listing_editable(listing, listing_id=parsed_listing_id)
    return vendor, listing


@router.post("/{listing_id}/images", response_model=ListingImageResponse)
def attach_listing_image(
    listing_id: str,
    body: AttachImageRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ListingImageResponse:
    parsed_listing_id = _parse_uuid(listing_id, field_name="listing_id")
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, parsed_listing_id)
    _assert_listing_owned_by_vendor(
        listing,
        str(vendor["id"]),
        listing_id=parsed_listing_id,
    )
    _assert_listing_editable(listing, listing_id=parsed_listing_id)

    if is_illustration(body.cloudinary_public_id):
        # Illustrations only enter a listing through the audited accept route (slot 2+).
        raise _refuse_illustration_as_photo(listing_id=parsed_listing_id, reason="attach")
    _require_own_photo(
        service_client.client,
        public_id=body.cloudinary_public_id,
        vendor_id=str(vendor["id"]),
    )

    existing = _list_images(service_client, parsed_listing_id)
    # Plan photo cap (flag `vendor_plans`): own uploads only, never above the
    # hard ≤8 rule. Photos already attached are never removed on a downgrade.
    max_images = MAX_IMAGES_PER_LISTING
    plan = resolve_effective_plan(service_client.client, str(vendor["id"]))
    if plan is not None:
        max_images = min(max_images, plan.max_images_per_listing)
    _enforce_image_cap(existing, listing_id=parsed_listing_id, max_images=max_images)

    content_sha256: str | None = None
    if body.content_sha256 is not None and shared_photos_enabled(service_client.client):
        content_sha256 = body.content_sha256
        if any(row.get("content_sha256") == content_sha256 for row in existing):
            raise AppError(
                code="duplicate_image",
                message="This photo is already on the listing",
                http_status=409,
                details={
                    "listing_id": parsed_listing_id,
                    "message_key": "vendor.listings.images.duplicate",
                },
            )

    position = body.position if body.position is not None else _next_position(existing)
    if position < 1 or position > MAX_IMAGES_PER_LISTING:
        raise AppError(
            code="validation_error",
            message="position must be between 1 and 8",
            http_status=400,
            details={"position": position},
        )
    if any(int(row.get("position", 0)) == position for row in existing):
        raise AppError(
            code="validation_error",
            message="position is already taken",
            http_status=400,
            details={"position": position},
        )

    response = (
        service_client.client.table("listing_images")
        .insert(
            {
                "listing_id": parsed_listing_id,
                "cloudinary_public_id": body.cloudinary_public_id,
                "position": position,
                **({"content_sha256": content_sha256} if content_sha256 else {}),
            }
        )
        .execute()
    )
    data = response.data if response is not None else None
    row: dict[str, Any] | None = None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        row = data[0]
    elif isinstance(data, dict):
        row = data

    if row is None:
        raise AppError(
            code="internal_error",
            message="Failed to attach listing image",
            http_status=500,
        )

    return _serialize_image(row)


@router.get("/{listing_id}/images/dedup", response_model=DedupCheckResponse)
async def check_listing_image_duplicate(
    sha256: Annotated[str, Query(min_length=64, max_length=64, pattern="^[0-9a-fA-F]{64}$")],
    context: Annotated[tuple[dict[str, Any], dict[str, Any]], Depends(_require_owned_listing)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> DedupCheckResponse:
    """Pre-upload dedup: lets the vendor app skip uploading bytes we already hold.

    Read-only. Scope: this listing, the listing's canonical product photos, and
    the caller's own earlier uploads — never another vendor's photos.
    """
    if not shared_photos_enabled(service_client.client):
        return DedupCheckResponse(enabled=False, match="none")
    vendor, listing = context
    product_id = listing.get("product_id")
    result = find_duplicate(
        service_client.client,
        vendor_id=str(vendor["id"]),
        listing_id=str(listing["id"]),
        product_id=str(product_id) if product_id else None,
        sha256=normalize_sha256(sha256),
    )
    return DedupCheckResponse(
        enabled=True,
        match=result.match,
        cloudinary_public_id=result.cloudinary_public_id or None,
    )


@router.delete("/{listing_id}/images/{image_id}", status_code=204)
def detach_listing_image(
    listing_id: str,
    image_id: str,
    _context: Annotated[tuple[dict[str, Any], dict[str, Any]], Depends(_require_owned_listing)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> None:
    parsed_listing_id = _parse_uuid(listing_id, field_name="listing_id")
    parsed_image_id = _parse_uuid(image_id, field_name="image_id")

    images = _list_images(service_client, parsed_listing_id)
    target = next((row for row in images if str(row.get("id")) == parsed_image_id), None)
    if target is None:
        raise AppError(
            code="not_found",
            message="Listing image not found",
            http_status=404,
            details={"image_id": parsed_image_id},
        )

    remaining_after = sorted(
        (row for row in images if str(row.get("id")) != parsed_image_id),
        key=lambda row: int(row.get("position", 0)),
    )
    if remaining_after and is_illustration(_public_id(remaining_after[0])):
        # Removing this photo would leave an illustration as the first (or only) image.
        raise _refuse_illustration_as_photo(listing_id=parsed_listing_id, reason="delete")

    (
        service_client.client.table("listing_images")
        .delete()
        .eq("id", parsed_image_id)
        .eq("listing_id", parsed_listing_id)
        .execute()
    )

    remaining = [row for row in images if str(row.get("id")) != parsed_image_id]
    remaining.sort(key=lambda row: int(row.get("position", 0)))
    temp_offset = 100
    for index, row in enumerate(remaining):
        (
            service_client.client.table("listing_images")
            .update({"position": temp_offset + index})
            .eq("id", str(row["id"]))
            .execute()
        )
    for index, row in enumerate(remaining):
        (
            service_client.client.table("listing_images")
            .update({"position": index + 1})
            .eq("id", str(row["id"]))
            .execute()
        )


@router.patch("/{listing_id}/images/reorder", response_model=list[ListingImageResponse])
def reorder_listing_images(
    listing_id: str,
    body: ReorderImagesRequest,
    _context: Annotated[tuple[dict[str, Any], dict[str, Any]], Depends(_require_owned_listing)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[ListingImageResponse]:
    parsed_listing_id = _parse_uuid(listing_id, field_name="listing_id")
    images = _list_images(service_client, parsed_listing_id)
    existing_ids = {str(row["id"]) for row in images}
    requested_ids = [_parse_uuid(image_id, field_name="image_id") for image_id in body.image_ids]

    if set(requested_ids) != existing_ids:
        raise AppError(
            code="validation_error",
            message="image_ids must match the listing's current images",
            http_status=400,
            details={"image_ids": body.image_ids},
        )

    by_id = {str(row["id"]): row for row in images}
    if requested_ids and is_illustration(_public_id(by_id[requested_ids[0]])):
        raise _refuse_illustration_as_photo(listing_id=parsed_listing_id, reason="reorder")

    temp_offset = 100
    for index, image_id in enumerate(requested_ids):
        (
            service_client.client.table("listing_images")
            .update({"position": temp_offset + index})
            .eq("id", image_id)
            .eq("listing_id", parsed_listing_id)
            .execute()
        )
    for index, image_id in enumerate(requested_ids):
        (
            service_client.client.table("listing_images")
            .update({"position": index + 1})
            .eq("id", image_id)
            .eq("listing_id", parsed_listing_id)
            .execute()
        )

    refreshed = _list_images(service_client, parsed_listing_id)
    return [_serialize_image(row) for row in refreshed]
