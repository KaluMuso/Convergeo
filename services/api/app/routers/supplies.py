"""Public supplies (wholesale) browse + detail — flag ``wholesale_buyer``.

Read-only. Buying goes through the EXISTING cart and checkout; those re-derive
tier price and MOQ server-side for the caller (see
``app.services.wholesale.access``). No new payment path.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from app.deps import get_supabase_client
from app.errors import AppError
from app.services.business.access import BusinessAccess, get_business_access
from app.services.wholesale.catalog import get_supply, list_supplies
from app.services.wholesale.flag import require_wholesale_buyer_enabled
from fastapi import APIRouter, Depends, Query, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

router = APIRouter(prefix="/supplies", tags=["supplies"])

PAGE_SIZE_DEFAULT = 24
PAGE_SIZE_MAX = 48


class SupplyTier(BaseModel):
    min_qty: int
    price_ngwee: int


class SupplyItem(BaseModel):
    id: str
    title: str
    vendor_name: str
    vendor_slug: str | None = None
    image_public_ids: list[str] = Field(default_factory=list)
    moq: int
    base_price_ngwee: int
    best_price_ngwee: int
    tiers: list[SupplyTier] = Field(default_factory=list)
    sale_unit: str = "each"
    in_stock: bool


class SuppliesListResponse(BaseModel):
    items: list[SupplyItem]
    total: int
    next_cursor: str | None = None


class SupplyDetailResponse(SupplyItem):
    """``can_buy`` is true only for a verified business buyer; others see prices
    and are pointed at the existing business application."""

    can_buy: bool
    buyer_status: str | None = None
    condition: Literal["new", "refurbished", "used"] = "new"
    product_class: Literal["A", "B", "C", "D", "E"] = "A"
    stock_mode: Literal["tracked", "always_available"] = "tracked"
    stock_qty: int | None = None
    unit_step_milli: int = 1000
    min_steps: int = 1
    lead_time_days: int | None = None
    vendor_capacity_per_week: int | None = None


def _guard(service: Any) -> None:
    require_wholesale_buyer_enabled(service)


@router.get("", response_model=SuppliesListResponse)
async def supplies_list(
    response: Response,
    service: Annotated[Any, Depends(get_supabase_client)],
    cursor: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=PAGE_SIZE_MAX)] = PAGE_SIZE_DEFAULT,
) -> SuppliesListResponse:
    _guard(service)
    items, next_pos = await run_in_threadpool(
        lambda: list_supplies(service.client, cursor=cursor, limit=limit)
    )
    response.headers["Cache-Control"] = "public, max-age=30"
    return SuppliesListResponse(
        items=[SupplyItem(**row) for row in items],
        total=len(items),
        next_cursor=str(next_pos) if next_pos is not None else None,
    )


@router.get("/{listing_id}", response_model=SupplyDetailResponse)
async def supply_detail(
    listing_id: UUID,
    response: Response,
    service: Annotated[Any, Depends(get_supabase_client)],
    access: Annotated[BusinessAccess, Depends(get_business_access)],
) -> SupplyDetailResponse:
    _guard(service)
    row = await run_in_threadpool(get_supply, service.client, str(listing_id))
    if row is None:
        raise AppError("listing.not_found", "Listing not found", 404)
    # Identity-dependent (can_buy): never shared-cache.
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"
    return SupplyDetailResponse(**row, can_buy=access.eligible, buyer_status=access.status)
