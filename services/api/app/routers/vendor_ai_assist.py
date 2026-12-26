"""Vendor text AI assist: description, specs, variant options (review before accept).

Flag-gated by ``admin_ai_assist``. Returns proposals only: it never writes a
listing, never prices, never makes photos. Vendors get no web lookup at launch.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.vendor_listings import _load_vendor_for_owner
from app.schemas.base import StrictModel
from app.services.admin_category_ai.guard import assert_admin_ai_enabled
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.listing_ai_assist import service
from app.services.listings.variants import load_variant_sets
from fastapi import APIRouter, Depends
from pydantic import Field

router = APIRouter(
    prefix="/vendor/ai-assist",
    tags=["vendor-ai-assist"],
    dependencies=[Depends(enforce_registered_policy)],
)

SubjectKind = Literal["product", "service", "event"]


class VariantGroupOut(StrictModel):
    name: str
    values: list[str]


class SourceOut(StrictModel):
    url: str
    title: str = ""


class SuggestRequest(StrictModel):
    kind: SubjectKind
    name: str = Field(min_length=2, max_length=120)
    brand: str | None = Field(default=None, max_length=80)
    category_name: str | None = Field(default=None, max_length=120)


class SuggestResponse(StrictModel):
    suggestion_id: str | None
    description: str
    spec: dict[str, str]
    variant_groups: list[VariantGroupOut]
    sources: list[SourceOut]
    #: Always true: the client must show this for review; nothing is published.
    review_required: bool = True


class DecisionRequest(StrictModel):
    decision: Literal["accepted", "rejected"]


class OkResponse(StrictModel):
    ok: bool = True


class CatalogOptionsResponse(StrictModel):
    product_id: str
    name: str
    brand: str | None
    spec: dict[str, Any]
    variant_groups: list[VariantGroupOut]


@router.post("/suggest", response_model=SuggestResponse)
async def vendor_suggest(
    body: SuggestRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> SuggestResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    result = await service.run_suggestion(
        service_client.client,
        role="vendor",
        actor_id=current_user.id,
        vendor_id=str(vendor["id"]),
        kind=body.kind,
        name=body.name.strip(),
        brand=body.brand,
        category_name=body.category_name,
        web_lookup=False,
    )
    return SuggestResponse(**result)


@router.post("/suggestions/{suggestion_id}/decision", response_model=OkResponse)
async def vendor_decision(
    suggestion_id: UUID,
    body: DecisionRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> OkResponse:
    service.record_decision(
        service_client.client,
        suggestion_id=str(suggestion_id),
        actor_id=current_user.id,
        decision=body.decision,
    )
    return OkResponse()


@router.get("/catalog/{product_id}/options", response_model=CatalogOptionsResponse)
async def catalog_options(
    product_id: UUID,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CatalogOptionsResponse:
    """Known catalog specs plus variant choices other sellers use. No AI call, no prices.

    The vendor ticks what they stock and sets their own price in the normal editor.
    """
    _load_vendor_for_owner(service_client, current_user.id)
    client = service_client.client
    assert_admin_ai_enabled(client)
    response = (
        client.table("products")
        .select("id,name,brand,spec,status")
        .eq("id", str(product_id))
        .maybe_single()
        .execute()
    )
    product = getattr(response, "data", None)
    if not isinstance(product, dict) or product.get("status") != "active":
        raise AppError(code="not_found", message="Product not found", http_status=404)
    listings = (
        client.table("vendor_listings")
        .select("id")
        .eq("product_id", str(product_id))
        .eq("status", "active")
        .limit(50)
        .execute()
    )
    rows = getattr(listings, "data", None)
    listing_ids = (
        [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
        if isinstance(rows, list)
        else []
    )
    merged: dict[str, dict[str, int]] = {}
    for variant_set in load_variant_sets(client, listing_ids).values():
        for group in variant_set.groups:
            counts = merged.setdefault(group.name, {})
            for value in group.values:
                counts[value.label] = counts.get(value.label, 0) + 1
    groups = [
        VariantGroupOut(
            name=name, values=[v for v, _ in sorted(c.items(), key=lambda x: -x[1])][:12]
        )
        for name, c in list(merged.items())[:3]
    ]
    spec = product.get("spec")
    return CatalogOptionsResponse(
        product_id=str(product["id"]),
        name=str(product["name"]),
        brand=str(product["brand"]) if product.get("brand") else None,
        spec=spec if isinstance(spec, dict) else {},
        variant_groups=groups,
    )
