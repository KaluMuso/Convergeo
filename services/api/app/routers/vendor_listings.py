from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from typing import Annotated, Any, Literal

from app.core.auth import CurrentUser, get_request_jwt_claims, require_role
from app.deps import get_supabase_client
from app.errors import AppError, field_value_error
from app.schemas.base import NgweeInt, StrictModel
from app.schemas.vendor_listing import (
    FulfilmentMode,
    ListingCondition,
    ProductClass,
    SaleUnit,
    StockMode,
    VendorListing,
)
from app.services.branches.context import scope_owner_vendor_query
from app.services.kyc.caps import (
    VendorCapLimits,
    enforce_publish_limit,
    is_plan_limit_db_error,
    plan_limit_error,
    require_listing_cap,
)
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.listings.field_errors import (
    COMPARE_AT_MAX_MULTIPLE,
    ListingIntent,
    issues_from_validation_error,
    listing_issue,
    map_listing_db_error,
)
from app.services.listings.product_class_policy import (
    enforce_attach_product_class,
    enforce_non_attach_staff_only_product_class,
    listing_actor_roles,
    listing_form_policy,
)
from app.services.moderation.prohibited import screen_listing
from app.services.moderation.prohibited_flags import record_prohibited_listing_attempt
from app.services.search import SuggestResponse, run_suggest
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, ValidationError, field_validator, model_validator

router = APIRouter(prefix="/vendor/listings", tags=["vendor-listings"])

ListingMode = Literal["attach", "new_canonical", "quick_list"]
ListingStatus = Literal["draft", "active"]
UsedGrade = Literal["used_excellent", "used_good", "used_fair", "parts_not_working"]
FulfilmentOption = Literal["lusaka_delivery", "pickup_shop", "pickup_nationwide"]
DEFAULT_FULFILMENT_OPTIONS: tuple[FulfilmentOption, ...] = ("lusaka_delivery", "pickup_shop")


class PriceTierInput(StrictModel):
    min_qty: int = Field(ge=1)
    price_ngwee: NgweeInt


class ListingCreateRequest(StrictModel):
    mode: ListingMode
    product_id: str | None = None
    product_name: str | None = None
    brand: str | None = None
    spec: dict[str, Any] | None = None
    category_id: str | None = None
    description: str | None = Field(default=None, max_length=5000)
    aliases: list[str] = Field(default_factory=list)
    title_override: str | None = None
    price_ngwee: NgweeInt
    compare_at_ngwee: NgweeInt | None = None
    product_class: ProductClass = "A"
    condition: ListingCondition
    sale_unit: SaleUnit = "each"
    unit_step_milli: int = Field(default=1000, ge=1)
    min_steps: int = Field(default=1, ge=1)
    fulfilment_mode: FulfilmentMode = "stocked"
    lead_time_days: int | None = Field(default=None, ge=1, le=365)
    vendor_capacity_per_week: int | None = Field(default=None, ge=1, le=9999)
    defect_notes: str | None = None
    # Grade for used stock. Omitted => used_good, which the vendor sees and can
    # change in the form; new/refurbished mirror the condition itself.
    condition_detail: UsedGrade | None = None
    fulfilment_options: list[FulfilmentOption] = Field(
        default_factory=lambda: list(DEFAULT_FULFILMENT_OPTIONS),
        min_length=1,
        max_length=3,
    )
    stock_mode: StockMode
    stock_qty: int | None = Field(default=None, ge=0)
    wholesale: bool = False
    price_tiers: list[PriceTierInput] | None = None
    moq: int = Field(default=1, ge=1)
    returnable: bool = False
    return_window_hours: int | None = None
    publish: bool = True

    @field_validator("fulfilment_options")
    @classmethod
    def fulfilment_options_unique(cls, value: list[FulfilmentOption]) -> list[FulfilmentOption]:
        if len(set(value)) != len(value):
            raise ValueError("fulfilment_options must not repeat an option")
        return value

    @field_validator("price_ngwee")
    @classmethod
    def price_must_be_positive(cls, value: int) -> int:
        if value <= 0:
            msg = "price_ngwee must be greater than zero"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def validate_mode_fields(self) -> ListingCreateRequest:
        if self.mode == "attach" and not self.product_id:
            raise field_value_error(
                "product_id", "product_id is required for attach mode", "product_required"
            )
        if self.mode == "new_canonical":
            if not self.product_name or not self.product_name.strip():
                raise field_value_error(
                    "product_name",
                    "product_name is required for new_canonical mode",
                    "title_required",
                )
            if not self.category_id:
                raise field_value_error(
                    "category_id",
                    "category_id is required for new_canonical mode",
                    "category_required",
                )
            if self.spec is not None:
                if len(self.spec) > 32 or any(
                    not key.strip() or len(key) > 80 for key in self.spec
                ):
                    raise field_value_error(
                        "spec",
                        "Specifications require at most 32 named details (80 characters per name)",
                        "spec_invalid",
                    )
                try:
                    encoded = json.dumps(
                        self.spec, ensure_ascii=False, allow_nan=False, separators=(",", ":")
                    )
                except (ValueError, TypeError) as exc:
                    raise field_value_error(
                        "spec", "Specifications must contain valid JSON values", "spec_invalid"
                    ) from exc
                if len(encoded.encode("utf-8")) > 32000:
                    raise field_value_error(
                        "spec", "Specifications exceed the 32000-byte limit", "spec_invalid"
                    )
        if self.mode == "quick_list":
            if not self.title_override or not self.title_override.strip():
                raise field_value_error(
                    "title_override",
                    "title_override is required for quick_list mode",
                    "title_required",
                )
        if self.returnable and self.return_window_hours is None:
            raise field_value_error(
                "return_window_hours",
                "return_window_hours is required when returnable is true",
                "return_window_required",
            )
        if self.compare_at_ngwee is not None and self.compare_at_ngwee <= self.price_ngwee:
            raise field_value_error(
                "compare_at_ngwee",
                "compare_at_ngwee must be greater than price_ngwee",
                "compare_at_too_low",
            )
        if (
            self.compare_at_ngwee is not None
            and self.compare_at_ngwee > self.price_ngwee * COMPARE_AT_MAX_MULTIPLE
        ):
            raise field_value_error(
                "compare_at_ngwee",
                "compare_at_ngwee must be at most 2x price_ngwee",
                "compare_at_too_high",
            )
        # Invalid canonical/standalone pairings get a stable AppError at the
        # shared create seam, before any product or listing row is written.
        if self.product_class in {"D", "E"} and (
            self.mode != "quick_list" or self.product_id is not None
        ):
            return self
        if self.mode == "quick_list" and self.product_class in {"A", "B", "C"}:
            return self
        # Missing/short standalone category or description is rejected at the
        # shared create seam with the stable standalone_details_required code.
        if self.product_class in {"D", "E"}:
            if self.category_id is not None:
                self.category_id = self.category_id.strip()
            if self.description is not None:
                self.description = self.description.strip()
        status: ListingStatus = (
            "draft" if self.mode == "new_canonical" or not self.publish else "active"
        )
        try:
            VendorListing(
                product_class=self.product_class,
                status=status,
                condition=self.condition,
                sale_unit=self.sale_unit,
                unit_step_milli=self.unit_step_milli,
                min_steps=self.min_steps,
                fulfilment_mode=self.fulfilment_mode,
                lead_time_days=self.lead_time_days,
                vendor_capacity_per_week=self.vendor_capacity_per_week,
                stock_mode=self.stock_mode,
                stock_qty=self.stock_qty,
                price_ngwee=self.price_ngwee,
                wholesale=self.wholesale,
                moq=self.moq,
                defect_notes=self.defect_notes,
            )
        except ValidationError as exc:
            first = issues_from_validation_error(exc)[0]
            raise field_value_error(first["field"], first["message"], first["code"]) from exc
        return self


class CommissionPreview(StrictModel):
    category_key: str
    rate_bps: int
    rate_percent: float


class CategoryOption(StrictModel):
    parent_id: str | None = None
    id: str
    name: str
    commission_key: str
    commission: CommissionPreview


class CanonicalPreviewResponse(StrictModel):
    product_id: str
    name: str
    brand: str | None
    spec: dict[str, Any]
    category_id: str
    category_name: str
    product_class: str | None = None
    commission: CommissionPreview


class ListingFormPolicyResponse(StrictModel):
    can_pick_product_class: bool
    quick_list_default_product_class: ProductClass


class ListingCreateResponse(StrictModel):
    listing_id: str
    mode: ListingMode
    status: str
    product_id: str | None
    product_status: str | None
    commission: CommissionPreview | None
    requires_evidence: bool = False


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _load_vendor_for_owner(
    service_client: ServiceRoleClient,
    owner_user_id: str,
) -> dict[str, Any]:
    response = (
        scope_owner_vendor_query(
            service_client.client.table("vendors")
            .select("id, owner_user_id, status, kyc_tier")
            .eq("owner_user_id", owner_user_id)
        )
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(
            code="forbidden",
            message="Authenticated user does not own a vendor profile",
            http_status=403,
            details={"message_key": "vendor.errors.not_found"},
        )
    return row


def _slugify(name: str) -> str:
    slug = re.sub(r"[^\w\s-]", "", name.lower())
    slug = re.sub(r"[-\s]+", "-", slug).strip("-")
    return slug[:80] or "product"


def _product_slug_taken(client: Any, candidate: str) -> bool:
    existing = client.table("products").select("id").eq("slug", candidate).maybe_single().execute()
    return _single_row(existing) is not None


def _unique_product_slug(
    service_client: ServiceRoleClient,
    base_name: str,
    brand: str | None = None,
) -> str:
    """Public ``/p/<slug>`` URL for a new canonical product.

    The plain name wins when free, so the first "A4 Copy Paper Ream" keeps a clean URL.
    On a clash we add the brand, then a short random id: never a guessable ``-1``.
    Existing slugs are never rewritten (merged products already 301 to the survivor),
    so old links keep working.
    """
    base = _slugify(base_name)
    client = service_client.client
    candidates = [base]
    brand_part = _slugify(brand) if brand and brand.strip() else ""
    if brand_part and brand_part != "product" and brand_part not in base:
        candidates.append(f"{base[: 80 - len(brand_part) - 1]}-{brand_part}")
    for candidate in candidates:
        if not _product_slug_taken(client, candidate):
            return candidate
    for _ in range(5):
        candidate = f"{base[:71]}-{uuid.uuid4().hex[:6]}"
        if not _product_slug_taken(client, candidate):
            return candidate
    return f"{base[:60]}-{uuid.uuid4().hex[:12]}"


def _validate_price_tiers_ordered(tiers: list[PriceTierInput]) -> None:
    if not tiers:
        return
    ordered = sorted(tiers, key=lambda tier: tier.min_qty)
    prev_qty = 0
    prev_price: int | None = None
    for tier in ordered:
        if tier.min_qty <= prev_qty:
            raise AppError(
                code="invalid_price_tiers",
                message="Price tiers must have strictly ascending min_qty",
                http_status=422,
                details={"message_key": "vendor.listings.errors.invalid_tiers"},
            )
        if prev_price is not None and tier.price_ngwee >= prev_price:
            raise AppError(
                code="invalid_price_tiers",
                message="Price tiers must have strictly descending unit prices",
                http_status=422,
                details={"message_key": "vendor.listings.errors.invalid_tiers"},
            )
        prev_qty = tier.min_qty
        prev_price = tier.price_ngwee


def _enforce_wholesale_tier(
    service_client: ServiceRoleClient,
    vendor: dict[str, Any],
    body: ListingCreateRequest,
) -> None:
    if not body.wholesale:
        return
    from app.services.kyc.eligibility import (
        require_wholesale_eligible,
        resolve_vendor_eligibility,
    )

    eligibility = resolve_vendor_eligibility(
        service_client,
        str(vendor["id"]),
        vendor_row=vendor,
    )
    require_wholesale_eligible(eligibility)
    if not body.price_tiers:
        raise AppError(
            code="validation_error",
            message="Wholesale listings require price_tiers",
            http_status=422,
            details={"message_key": "vendor.listings.errors.wholesale_tiers_required"},
        )


def _load_commission(
    service_client: ServiceRoleClient,
    commission_key: str,
) -> CommissionPreview:
    response = (
        service_client.client.table("commission_rates")
        .select("category_key, rate_bps")
        .eq("category_key", commission_key)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        rate_bps = 800
        commission_key = "default"
    else:
        rate_bps = int(row["rate_bps"])
    return CommissionPreview(
        category_key=commission_key,
        rate_bps=rate_bps,
        rate_percent=rate_bps / 100,
    )


def _load_product_with_category(
    service_client: ServiceRoleClient,
    product_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("products")
        .select(
            "id, name, brand, spec, category_id, status, product_class, "
            "categories(name, commission_key)"
        )
        .eq("id", product_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(
            code="not_found",
            message="Product not found",
            http_status=404,
            details={"message_key": "vendor.listings.errors.product_not_found"},
        )
    return row


def _load_category_commission_key(
    service_client: ServiceRoleClient,
    category_id: str,
) -> tuple[str, str]:
    response = (
        service_client.client.table("categories")
        .select("id, name, commission_key, prohibited, status, show_in_vendor")
        .eq("id", category_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(
            code="not_found",
            message="Category not found",
            http_status=404,
            details={"message_key": "vendor.listings.errors.category_not_found"},
        )
    if bool(row.get("prohibited")):
        # D8 geo-fence: a category flagged prohibited may never be listed.
        raise AppError(
            code="prohibited_listing",
            message="Listing contains a prohibited category or keyword",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.submitFailed",
                "reason": "category",
                "matched": str(row.get("name", "")),
            },
        )
    if row.get("status", "published") != "published" or row.get("show_in_vendor") is False:
        # Admin blocked/drafted the category (or hid it from vendors): no NEW listings in it.
        # Existing listings are untouched and stay readable.
        raise AppError(
            code="category_unavailable",
            message="This category is not available for new listings",
            http_status=422,
            details={"message_key": "vendor.listings.errors.categoryUnavailable"},
        )
    return str(row["name"]), str(row["commission_key"])


def _serialize_price_tiers(tiers: list[PriceTierInput] | None) -> list[dict[str, int]] | None:
    if not tiers:
        return None
    return [{"min_qty": tier.min_qty, "price_ngwee": tier.price_ngwee} for tier in tiers]


def _resolve_listing_status(mode: ListingMode, publish: bool) -> str:
    if mode == "new_canonical":
        return "draft"
    return "active" if publish else "draft"


@router.get("/categories", response_model=list[CategoryOption])
def list_listing_categories(
    _current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[CategoryOption]:
    response = (
        service_client.client.table("categories")
        .select("id, name, parent_id, commission_key, prohibited, position, status, show_in_vendor")
        .eq("prohibited", False)
        .order("position")
        .execute()
    )
    data = getattr(response, "data", None)
    rows = data if isinstance(data, list) else []
    options: list[CategoryOption] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        # Admin-controlled taxonomy: blocked/draft or vendor-hidden nodes are not offered.
        if row.get("status", "published") != "published" or row.get("show_in_vendor") is False:
            continue
        commission_key = str(row.get("commission_key", "default"))
        options.append(
            CategoryOption(
                id=str(row["id"]),
                parent_id=str(row["parent_id"]) if row.get("parent_id") else None,
                name=str(row["name"]),
                commission_key=commission_key,
                commission=_load_commission(service_client, commission_key),
            )
        )
    return options


@router.get("/canonical-search", response_model=SuggestResponse)
def search_canonical_products(
    q: Annotated[str, Query(min_length=1, max_length=80)],
    _current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> SuggestResponse:
    """Find active catalogue products to attach a listing to.

    Unlike the public ``/search/suggest`` this keeps products nobody sells yet (a
    paused or deleted last listing), so a vendor never re-creates a product that
    already exists. Only ``active`` products are returned; pending/merged ones
    cannot be attached.
    """
    result = run_suggest(
        service_client.client,
        query=q,
        kind="products",
        limit=limit * 3,
        include_wholesale=True,
        include_offerless=True,
    )
    product_ids = [s.entity_id for s in result.suggestions if s.entity_kind == "product"]
    if not product_ids:
        return SuggestResponse(query=result.query, suggestions=[])
    rows = (
        service_client.client.table("products")
        .select("id")
        .in_("id", product_ids)
        .eq("status", "active")
        .execute()
    )
    data = getattr(rows, "data", None) or []
    active = {str(row["id"]).lower() for row in data if isinstance(row, dict)}
    kept = [
        s
        for s in result.suggestions
        if s.entity_kind == "product" and s.entity_id.lower() in active
    ][:limit]
    return SuggestResponse(query=result.query, suggestions=kept)


@router.get("/form-policy", response_model=ListingFormPolicyResponse)
def get_listing_form_policy(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    request: Request,
) -> ListingFormPolicyResponse:
    jwt_claims = get_request_jwt_claims(request)
    policy = listing_form_policy(db_roles=current_user.roles, jwt_claims=jwt_claims)
    return ListingFormPolicyResponse.model_validate(policy)


@router.get("/canonical/{product_id}", response_model=CanonicalPreviewResponse)
async def get_canonical_preview(
    product_id: str,
    _current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CanonicalPreviewResponse:
    product = _load_product_with_category(service_client, product_id)
    if product.get("status") != "active":
        raise AppError(
            code="product_not_attachable",
            message="Only active canonical products can be attached",
            http_status=422,
            details={"message_key": "vendor.listings.errors.product_not_active"},
        )

    categories = product.get("categories")
    if not isinstance(categories, dict):
        raise AppError(
            code="internal_error",
            message="Product category data is missing",
            http_status=500,
        )

    commission_key = str(categories.get("commission_key", "default"))
    commission = _load_commission(service_client, commission_key)
    spec = product.get("spec")
    if not isinstance(spec, dict):
        spec = {}

    return CanonicalPreviewResponse(
        product_id=str(product["id"]),
        name=str(product["name"]),
        brand=str(product["brand"]) if product.get("brand") else None,
        spec=spec,
        category_id=str(product["category_id"]),
        category_name=str(categories.get("name", "")),
        product_class=str(product["product_class"]) if product.get("product_class") else None,
        commission=commission,
    )


@router.post("", response_model=ListingCreateResponse)
async def create_listing(
    body: ListingCreateRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    request: Request,
    limits: Annotated[VendorCapLimits, Depends(require_listing_cap)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ListingCreateResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    if _resolve_listing_status(body.mode, body.publish) == "active":
        # Publishing counts against the plan's active-listing limit; a draft never does.
        enforce_publish_limit(limits)
    jwt_claims = get_request_jwt_claims(request)
    actor_roles = listing_actor_roles(db_roles=current_user.roles, jwt_claims=jwt_claims)
    return create_listing_for_vendor(
        service_client,
        vendor=vendor,
        body=body,
        actor_roles=actor_roles,
    )


def create_listing_for_vendor(
    service_client: ServiceRoleClient,
    *,
    vendor: dict[str, Any],
    body: ListingCreateRequest,
    actor_roles: frozenset[str] | None = None,
    insert_listing: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> ListingCreateResponse:
    """The listing-creation seam, callable without an HTTP request.

    This is the single implementation behind ``POST /vendor/listings``. M18-P05's
    WhatsApp-intake handoff calls it directly so an intake-born listing goes
    through *exactly* the same prohibited-content screen, wholesale-tier check,
    price-tier validation and status resolution as one typed into the vendor
    app — rather than an intake-specific insert that could drift from them.

    Callers are responsible for the KYC listing cap (the route does it via
    ``require_listing_cap``; M18-P05 calls ``enforce_listing_cap`` explicitly).
    ``insert_listing`` is an internal intake hook, never a request field; it
    replaces only insertion after all shared validation and payload construction.
    """
    vendor_id = str(vendor["id"])
    effective_roles = actor_roles if actor_roles is not None else frozenset()
    enforce_non_attach_staff_only_product_class(
        actor_roles=effective_roles,
        product_class=body.product_class,
        mode=body.mode,
    )
    # A draft is never judged against publish/release policy: only structural
    # problems can block it. Policy rejections are reported as publish-blocked.
    intent: ListingIntent = "publish" if body.mode != "new_canonical" and body.publish else "draft"

    if body.mode == "quick_list" and body.product_class in {"A", "B", "C"}:
        raise AppError(
            code="canonical_product_required",
            message="Class A, B and C listings require a canonical product",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.canonicalRequired",
                "product_class": body.product_class,
                "intent": intent,
                "fields": [listing_issue("product_class", "canonical_product_required")],
            },
        )

    if body.product_class in {"D", "E"} and (
        body.mode != "quick_list" or body.product_id is not None
    ):
        raise AppError(
            code="standalone_product_class_required",
            message="Class D and E listings must be standalone offers",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.standalone_required",
                "product_class": body.product_class,
                "required_mode": "quick_list",
                "intent": intent,
                "fields": [listing_issue("product_class", "standalone_required")],
            },
        )

    if body.mode == "quick_list":
        if body.product_id is not None:
            raise AppError(
                code="standalone_product_class_required",
                message="Standalone listings cannot attach a catalogue product",
                http_status=422,
                details={
                    "message_key": "vendor.listings.errors.standalone_required",
                    "intent": intent,
                    "fields": [listing_issue("product_id", "standalone_required")],
                },
            )
        missing_fields: list[dict[str, str]] = []
        if not body.category_id:
            missing_fields.append(listing_issue("category_id", "category_required"))
        if len((body.description or "").strip()) < 20:
            missing_fields.append(listing_issue("description", "description_too_short"))
        if missing_fields:
            raise AppError(
                code="standalone_details_required",
                message="Select a category and provide a description of at least 20 characters",
                http_status=422,
                details={
                    "message_key": "vendor.listings.errors.standaloneDetailsRequired",
                    "intent": intent,
                    "fields": missing_fields,
                },
            )

    # Resolve the vendor-supplied category up front so the moderation screen's
    # category-block layer runs and DB-flagged prohibited categories are rejected
    # (D8) before anything is written.
    category_name: str | None = None
    resolved_commission_key: str | None = None
    if body.mode in {"new_canonical", "quick_list"} and body.category_id:
        category_name, resolved_commission_key = _load_category_commission_key(
            service_client,
            body.category_id,
        )

    guard = screen_listing(
        title=body.title_override or body.product_name,
        description=" ".join(part for part in (body.brand, body.description) if part),
        category=category_name,
    )
    if not guard.allowed:
        record_prohibited_listing_attempt(
            service_client.client,
            vendor_id=vendor_id,
            title=body.title_override or body.product_name,
            reason=guard.reason or "keyword",
            matched=guard.matched,
            reporter_user_id=str(vendor.get("owner_user_id") or "") or None,
        )
        raise AppError(
            code="prohibited_listing",
            message="Listing contains a prohibited category or keyword",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.submitFailed",
                "reason": guard.reason,
                "matched": guard.matched,
                "intent": intent,
                "fields": [
                    listing_issue(
                        "category_id" if guard.reason == "category" else "title_override",
                        "prohibited_listing",
                        "This item or category cannot be sold on Convergeo.",
                    )
                ],
            },
        )

    _enforce_wholesale_tier(service_client, vendor, body)
    if body.price_tiers:
        _validate_price_tiers_ordered(body.price_tiers)

    client = service_client.client
    product_id: str | None = None
    product_status: str | None = None
    commission: CommissionPreview | None = None

    attach_product_class: ProductClass | None = None
    if body.mode == "attach":
        assert body.product_id is not None
        product = _load_product_with_category(service_client, body.product_id)
        if product.get("status") != "active":
            raise AppError(
                code="product_not_attachable",
                message="Only active canonical products can be attached",
                http_status=422,
                details={"message_key": "vendor.listings.errors.product_not_active"},
            )
        canonical_class = str(product.get("product_class") or "A")  # type: ignore[assignment]
        attach_product_class = enforce_attach_product_class(
            actor_roles=effective_roles,
            requested_class=body.product_class,
            canonical_class=canonical_class,  # type: ignore[arg-type]
        )
        product_id = str(product["id"])
        product_status = str(product["status"])
        categories = product.get("categories")
        commission_key = "default"
        if isinstance(categories, dict):
            commission_key = str(categories.get("commission_key", "default"))
        commission = _load_commission(service_client, commission_key)

    elif body.mode == "new_canonical":
        assert body.product_name is not None
        assert body.category_id is not None
        assert resolved_commission_key is not None
        commission = _load_commission(service_client, resolved_commission_key)
        slug = _unique_product_slug(service_client, body.product_name, body.brand)
        product_insert = (
            client.table("products")
            .insert(
                {
                    "name": body.product_name.strip(),
                    "slug": slug,
                    "brand": body.brand.strip() if body.brand else None,
                    "spec": body.spec or {},
                    "description": (body.description or "").strip() or None,
                    "category_id": body.category_id,
                    "aliases": body.aliases,
                    "status": "pending_moderation",
                }
            )
            .execute()
        )
        created_product = _single_row(product_insert)
        if created_product is None:
            raise AppError(
                code="internal_error",
                message="Failed to create canonical product",
                http_status=500,
            )
        product_id = str(created_product["id"])
        product_status = "pending_moderation"

    listing_payload: dict[str, Any] = {
        "vendor_id": vendor_id,
        "product_id": product_id,
        "title_override": body.title_override.strip() if body.title_override else None,
        "price_ngwee": body.price_ngwee,
        "compare_at_ngwee": body.compare_at_ngwee,
        "product_class": (
            attach_product_class if attach_product_class is not None else body.product_class
        ),
        "condition": body.condition,
        "sale_unit": body.sale_unit,
        "unit_step_milli": body.unit_step_milli,
        "min_steps": body.min_steps,
        "fulfilment_mode": body.fulfilment_mode,
        "lead_time_days": body.lead_time_days,
        "vendor_capacity_per_week": body.vendor_capacity_per_week,
        "defect_notes": body.defect_notes.strip() if body.defect_notes else None,
        "stock_mode": body.stock_mode,
        "stock_qty": body.stock_qty,
        "wholesale": body.wholesale,
        "price_tiers": _serialize_price_tiers(body.price_tiers),
        "moq": body.moq,
        "returnable": body.returnable,
        "return_window_hours": body.return_window_hours,
        "status": _resolve_listing_status(body.mode, body.publish),
    }

    listing_payload["fulfilment_options"] = list(body.fulfilment_options)

    # The SQL parent-condition constraint requires the grade to match the
    # condition. New/refurbished mirror it; used stock takes the vendor's chosen
    # grade (default used_good) -- never leave the column default 'new', which the
    # constraint rejects for used rows.
    if body.condition in {"new", "refurbished"}:
        listing_payload["condition_detail"] = body.condition
    else:
        listing_payload["condition_detail"] = body.condition_detail or "used_good"

    if body.mode == "quick_list":
        listing_payload["product_id"] = None
        listing_payload["category_id"] = body.category_id
    if body.description is not None:
        listing_payload["description"] = body.description.strip()
    elif body.mode == "quick_list":
        listing_payload["description"] = ""

    try:
        if insert_listing is None:
            # The database guard makes quota admission atomic across API/import writers.
            listing_insert = client.table("vendor_listings").insert(listing_payload).execute()
            created_listing = _single_row(listing_insert)
        else:
            # Intake retains every shared validation and uses its same-client RPC
            # solely for the canonical-locked insert. Never fall back on RPC failure.
            created_listing = insert_listing(listing_payload)
    except Exception as exc:
        if is_plan_limit_db_error(exc):
            raise plan_limit_error(max_listings=None, active_listings=None, plan_key=None) from exc
        if (
            getattr(exc, "code", None) == "PT403"
            and getattr(exc, "message", None) == "listing_cap_exceeded"
        ):
            raise AppError(
                code="listing_cap_exceeded",
                message="Vendor listing limit reached",
                http_status=403,
                details={"message_key": "vendor.caps.listing_limit"},
            ) from exc
        mapped = map_listing_db_error(exc, intent=intent)
        if mapped is not None:
            raise mapped from exc
        raise
    if created_listing is None:
        raise AppError(
            code="internal_error",
            message="Failed to create listing",
            http_status=500,
        )

    return ListingCreateResponse(
        listing_id=str(created_listing["id"]),
        mode=body.mode,
        status=str(created_listing["status"]),
        product_id=product_id,
        product_status=product_status,
        commission=commission,
        requires_evidence=body.condition == "used",
    )
