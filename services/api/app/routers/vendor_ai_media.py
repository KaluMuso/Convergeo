"""Vendor AI listing media. Each feature is flag-gated (default OFF) and proposal-only.

Accept/reject goes through the existing /vendor/ai-assist/suggestions/{id}/decision
audit endpoint. Nothing here writes a listing.
"""

from __future__ import annotations

import os
from typing import Annotated

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.routers.vendor_ai_assist import VariantGroupOut
from app.routers.vendor_listings import _load_vendor_for_owner
from app.schemas.base import StrictModel
from app.services.ai_media import flags, illustration, photo_listing
from app.services.kyc.state_machine import ServiceRoleClient
from app.settings import get_settings
from fastapi import APIRouter, Depends, Path
from pydantic import Field, model_validator

router = APIRouter(
    prefix="/vendor/ai-media",
    tags=["vendor-ai-media"],
    dependencies=[Depends(enforce_registered_policy)],
)

_UUID_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


class FeaturesResponse(StrictModel):
    features: dict[str, bool]


class PhotoListingRequest(StrictModel):
    """Either a listing image the shop already has, or a photo just uploaded to its own folder."""

    image_id: str | None = Field(default=None, pattern=_UUID_PATTERN)
    cloudinary_public_id: str | None = Field(default=None, min_length=1, max_length=300)

    @model_validator(mode="after")
    def exactly_one_source(self) -> PhotoListingRequest:
        if (self.image_id is None) == (self.cloudinary_public_id is None):
            raise ValueError("send exactly one of image_id or cloudinary_public_id")
        return self


class PhotoListingResponse(StrictModel):
    suggestion_id: str | None
    name: str
    category: str
    brand: str
    spec: dict[str, str]
    variant_groups: list[VariantGroupOut]
    review_required: bool = True


@router.get("/features", response_model=FeaturesResponse)
async def features(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> FeaturesResponse:
    """Which AI media buttons this deployment shows. All false unless King flips a flag."""
    _load_vendor_for_owner(service_client, current_user.id)
    return FeaturesResponse(features=flags.enabled_features(service_client.client))


@router.post("/photo-listing", response_model=PhotoListingResponse)
async def photo_listing_suggest(
    body: PhotoListingRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> PhotoListingResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    cloudinary_url = os.environ.get("CLOUDINARY_URL", "").strip()
    result = await photo_listing.run_photo_listing(
        service_client.client,
        actor_id=current_user.id,
        vendor_id=str(vendor["id"]),
        image_id=body.image_id.lower() if body.image_id else None,
        cloudinary_public_id=body.cloudinary_public_id,
        cloudinary_url=cloudinary_url,
        folder_prefix=get_settings().cloudinary_folder_prefix,
    )
    return PhotoListingResponse(**result)


class IllustrationRequest(StrictModel):
    listing_id: str = Field(pattern=_UUID_PATTERN)
    name: str = Field(min_length=2, max_length=120)


class IllustrationResponse(StrictModel):
    suggestion_id: str | None
    public_id: str
    #: Shown with the preview; the label is also derived from the asset id everywhere.
    label_key: str = "aiMedia.illustrationLabel"
    review_required: bool = True


class IllustrationAcceptResponse(StrictModel):
    listing_id: str
    image_id: str
    public_id: str
    position: int


@router.post("/illustration", response_model=IllustrationResponse)
async def illustration_suggest(
    body: IllustrationRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> IllustrationResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    result = await illustration.run_illustration(
        service_client.client,
        actor_id=current_user.id,
        vendor_id=str(vendor["id"]),
        listing_id=body.listing_id.lower(),
        name=body.name,
        folder_prefix=get_settings().cloudinary_folder_prefix,
    )
    return IllustrationResponse(**result)


@router.post("/illustration/{suggestion_id}/accept", response_model=IllustrationAcceptResponse)
async def illustration_accept(
    suggestion_id: Annotated[str, Path(pattern=_UUID_PATTERN)],
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> IllustrationAcceptResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    result = illustration.accept_illustration(
        service_client.client,
        actor_id=current_user.id,
        vendor_id=str(vendor["id"]),
        suggestion_id=suggestion_id.lower(),
    )
    return IllustrationAcceptResponse(
        listing_id=result["listing_id"],
        image_id=result["image_id"],
        public_id=result["public_id"],
        position=result["position"],
    )
