"""Admin-only catalog duplicate hints and listing pre-check review flags."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.auth import CurrentUser, require_moderator
from app.deps import get_supabase_client
from app.routers.admin_base import router as admin_router
from app.schemas.base import StrictModel
from app.services.listing_ai_assist.duplicate_check import DuplicateMatch, find_catalog_duplicates
from app.services.listing_ai_assist.precheck import run_listing_precheck
from app.services.listing_ai_assist.review_flags import list_flags, update_flag_status
from fastapi import APIRouter, Depends, Query
from pydantic import Field

listing_ai_router = APIRouter(prefix="/ai-listing-assist", tags=["admin-listing-ai-assist"])


class DuplicateCheckRequest(StrictModel):
    name: str = Field(min_length=2, max_length=160)
    brand: str | None = Field(default=None, max_length=80)
    category_id: str = Field(min_length=36, max_length=36)
    exclude_product_id: str | None = Field(default=None, min_length=36, max_length=36)


class DuplicateMatchOut(StrictModel):
    product_id: UUID
    name: str
    brand: str | None = None
    slug: str
    status: str
    trgm_score: float
    vector_score: float
    combined_score: float


class DuplicateCheckResponse(StrictModel):
    matches: list[DuplicateMatchOut]
    degraded: bool = False
    degrade_reason: str | None = None


class ReviewFlagOut(StrictModel):
    id: UUID
    flag_kind: str
    status: str
    vendor_id: UUID | None = None
    product_id: UUID | None = None
    listing_id: UUID | None = None
    summary: str
    detail: dict[str, Any]
    created_at: str
    updated_at: str


class FlagStatusRequest(StrictModel):
    status: Literal["dismissed", "actioned"]


class OkResponse(StrictModel):
    ok: bool = True


def _match_out(row: DuplicateMatch) -> DuplicateMatchOut:
    return DuplicateMatchOut(
        product_id=UUID(row.product_id),
        name=row.name,
        brand=row.brand,
        slug=row.slug,
        status=row.status,
        trgm_score=row.trgm_score,
        vector_score=row.vector_score,
        combined_score=row.combined_score,
    )


@listing_ai_router.post("/duplicate-check", response_model=DuplicateCheckResponse)
async def duplicate_check(
    body: DuplicateCheckRequest,
    current_user: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> DuplicateCheckResponse:
    """Return possible canonical duplicates; optional review flags when matches exist."""
    matches, reason = await find_catalog_duplicates(
        service_client.client,
        name=body.name.strip(),
        brand=body.brand,
        category_id=body.category_id,
        exclude_product_id=body.exclude_product_id,
        actor_id=current_user.id,
        persist_hints=True,
    )
    return DuplicateCheckResponse(
        matches=[_match_out(m) for m in matches],
        degraded=reason is not None and not matches,
        degrade_reason=reason,
    )


@listing_ai_router.post("/precheck/{listing_id}", response_model=OkResponse)
async def precheck_listing(
    listing_id: UUID,
    current_user: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> OkResponse:
    await run_listing_precheck(
        service_client.client, listing_id=str(listing_id), actor_id=current_user.id
    )
    return OkResponse()


@listing_ai_router.get("/review-flags", response_model=list[ReviewFlagOut])
async def review_flags(
    _: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[Any, Depends(get_supabase_client)],
    status: Annotated[Literal["open", "dismissed", "actioned"], Query()] = "open",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ReviewFlagOut]:
    rows = list_flags(service_client.client, status=status, limit=limit)
    return [
        ReviewFlagOut(
            id=UUID(str(row["id"])),
            flag_kind=str(row["flag_kind"]),
            status=str(row["status"]),
            vendor_id=UUID(str(row["vendor_id"])) if row.get("vendor_id") else None,
            product_id=UUID(str(row["product_id"])) if row.get("product_id") else None,
            listing_id=UUID(str(row["listing_id"])) if row.get("listing_id") else None,
            summary=str(row["summary"]),
            detail=row.get("detail") if isinstance(row.get("detail"), dict) else {},
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )
        for row in rows
    ]


@listing_ai_router.patch("/review-flags/{flag_id}", response_model=OkResponse)
async def update_review_flag(
    flag_id: UUID,
    body: FlagStatusRequest,
    current_user: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[Any, Depends(get_supabase_client)],
) -> OkResponse:
    updated = update_flag_status(
        service_client.client,
        flag_id=str(flag_id),
        status=body.status,
        reviewed_by=current_user.id,
    )
    if updated is None:
        from app.errors import AppError

        raise AppError(code="not_found", message="Flag not found or not open", http_status=404)
    return OkResponse()


admin_router.include_router(listing_ai_router)