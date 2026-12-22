from __future__ import annotations

from typing import Annotated, Any, Literal

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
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
    VendorListingEvidenceImage,
)
from app.services.branches.context import scope_owner_vendor_query
from app.services.customer_cache.listing_revalidate import revalidate_listing_change
from app.services.inventory.adjustment import adjust_stock, stock_context
from app.services.kyc.caps import (
    enforce_publish_limit,
    is_plan_limit_db_error,
    load_vendor_cap_limits_by_id,
    plan_limit_error,
)
from app.services.kyc.state_machine import ServiceRoleClient
from app.services.listings.field_errors import (
    COMPARE_AT_MAX_MULTIPLE,
    issues_from_validation_error,
    listing_field_error,
    map_listing_db_error,
)
from app.services.listings.price_guards import (
    assert_compare_at_above_price,
    assert_listing_editable,
)
from app.services.moderation.prohibited import screen_listing
from app.services.moderation.prohibited_flags import record_prohibited_listing_attempt
from app.services.stock.revalidate import CartLineSnapshot, RevalidateResult, revalidate_lines
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import Field, ValidationError, field_validator, model_validator

router = APIRouter(
    prefix="/vendor/listings",
    tags=["vendor-listings-manage"],
    dependencies=[Depends(enforce_registered_policy)],
)
ListingStatus = Literal["draft", "active", "paused"]
UsedGrade = Literal["used_excellent", "used_good", "used_fair", "parts_not_working"]
FulfilmentOption = Literal["lusaka_delivery", "pickup_shop", "pickup_nationwide"]
DEFAULT_FULFILMENT_OPTIONS: tuple[FulfilmentOption, ...] = ("lusaka_delivery", "pickup_shop")
OPEN_ORDER_STATUSES = frozenset(
    {"placed", "confirmed", "processing", "ready", "shipped", "delivered"}
)


class PriceTierInput(StrictModel):
    min_qty: int = Field(ge=1)
    price_ngwee: NgweeInt


class ListingImageSummary(StrictModel):
    id: str
    listing_id: str
    cloudinary_public_id: str
    position: int


class ListingSummary(StrictModel):
    id: str
    title: str
    price_ngwee: int
    compare_at_ngwee: int | None = None
    product_class: ProductClass
    condition: ListingCondition
    sale_unit: SaleUnit
    unit_step_milli: int
    min_steps: int
    fulfilment_mode: FulfilmentMode
    lead_time_days: int | None
    vendor_capacity_per_week: int | None
    defect_notes: str | None
    condition_detail: str | None = None
    fulfilment_options: list[FulfilmentOption] = Field(
        default_factory=lambda: list(DEFAULT_FULFILMENT_OPTIONS)
    )
    stock_mode: StockMode
    stock_qty: int | None
    wholesale: bool
    price_tiers: list[dict[str, int]] | None = None
    moq: int
    returnable: bool
    return_window_hours: int | None
    free_delivery: bool = False
    weight_grams: int | None = None
    status: str
    product_id: str | None
    product_status: str | None = None
    images: list[ListingImageSummary] = Field(default_factory=list)


class ListingUpdateRequest(StrictModel):
    price_ngwee: NgweeInt | None = None
    compare_at_ngwee: NgweeInt | None = None
    product_class: ProductClass | None = None
    condition: ListingCondition | None = None
    sale_unit: SaleUnit | None = None
    unit_step_milli: int | None = Field(default=None, ge=1)
    min_steps: int | None = Field(default=None, ge=1)
    fulfilment_mode: FulfilmentMode | None = None
    lead_time_days: int | None = Field(default=None, ge=1, le=365)
    vendor_capacity_per_week: int | None = Field(default=None, ge=1, le=9999)
    defect_notes: str | None = None
    condition_detail: UsedGrade | None = None
    fulfilment_options: list[FulfilmentOption] | None = Field(
        default=None, min_length=1, max_length=3
    )
    stock_mode: StockMode | None = None
    stock_qty: int | None = Field(default=None, ge=0)
    wholesale: bool | None = None
    price_tiers: list[PriceTierInput] | None = None
    moq: int | None = Field(default=None, ge=1)
    returnable: bool | None = None
    return_window_hours: int | None = None
    #: Vendor-funded free delivery for this listing (the vendor bears the courier fee).
    free_delivery: bool | None = None
    #: Shipping weight per unit in grams; null clears it (unknown weight never qualifies
    #: for automatic free delivery). Mirrors the DB check (1..10,000,000).
    weight_grams: int | None = Field(default=None, ge=1, le=10_000_000)
    status: ListingStatus | None = None

    @field_validator("price_ngwee")
    @classmethod
    def price_must_be_positive(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            msg = "price_ngwee must be greater than zero"
            raise ValueError(msg)
        return value

    @field_validator("fulfilment_options")
    @classmethod
    def fulfilment_options_unique(
        cls, value: list[FulfilmentOption] | None
    ) -> list[FulfilmentOption] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("fulfilment_options must not repeat an option")
        return value

    @model_validator(mode="after")
    def validate_return_window(self) -> ListingUpdateRequest:
        if self.returnable is True and self.return_window_hours is None:
            raise field_value_error(
                "return_window_hours",
                "return_window_hours is required when returnable is true",
                "return_window_required",
            )
        # When both are supplied together, enforce a positive discount here for a
        # friendly error; the compare-at-only case is checked in _apply_listing_update
        # against the stored price (and the DB check constraint is the backstop).
        if (
            self.compare_at_ngwee is not None
            and self.price_ngwee is not None
            and self.compare_at_ngwee <= self.price_ngwee
        ):
            raise field_value_error(
                "compare_at_ngwee",
                "compare_at_ngwee must be greater than price_ngwee",
                "compare_at_too_low",
            )
        if (
            self.compare_at_ngwee is not None
            and self.price_ngwee is not None
            and self.compare_at_ngwee > self.price_ngwee * COMPARE_AT_MAX_MULTIPLE
        ):
            raise field_value_error(
                "compare_at_ngwee",
                "compare_at_ngwee must be at most 2x price_ngwee",
                "compare_at_too_high",
            )
        return self


class StockAdjustRequest(StrictModel):
    operation_id: str = Field(
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    )
    location_id: str | None = Field(
        default=None,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
    )
    delta: int = Field(ge=-999_999, le=999_999)
    reason: str = Field(min_length=1, max_length=240)
    sale_unit: SaleUnit
    unit_step_milli: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_adjustment(self) -> StockAdjustRequest:
        if self.delta == 0 or not self.reason.strip():
            raise ValueError("A nonzero delta and a reason are required")
        return self


class CartRevalidationSummary(StrictModel):
    triggered: bool
    affected_carts: int
    has_changes: bool


class ListingUpdateResponse(StrictModel):
    listing: ListingSummary
    cart_revalidation: CartRevalidationSummary | None = None


class ListingDeleteResponse(StrictModel):
    listing_id: str
    deleted: bool
    paused_instead: bool
    status: str
    message_key: str


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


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


def _serialize_price_tiers(tiers: list[PriceTierInput] | None) -> list[dict[str, int]] | None:
    if tiers is None:
        return None
    if not tiers:
        return []
    return [{"min_qty": tier.min_qty, "price_ngwee": tier.price_ngwee} for tier in tiers]


def _listing_title(row: dict[str, Any]) -> str:
    title_override = row.get("title_override")
    if isinstance(title_override, str) and title_override.strip():
        return title_override.strip()
    products = row.get("products")
    if isinstance(products, dict):
        name = products.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return "Listing"


def _listing_images(row: dict[str, Any]) -> list[ListingImageSummary]:
    raw_images = row.get("listing_images")
    if not isinstance(raw_images, list):
        return []
    images: list[ListingImageSummary] = []
    for image in raw_images:
        if not isinstance(image, dict):
            continue
        try:
            images.append(
                ListingImageSummary(
                    id=str(image["id"]),
                    listing_id=str(image["listing_id"]),
                    cloudinary_public_id=str(image["cloudinary_public_id"]),
                    position=int(image["position"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(images, key=lambda image: image.position)


def _row_product_status(row: dict[str, Any]) -> str | None:
    products = row.get("products")
    if isinstance(products, dict):
        status = products.get("status")
        if status is not None:
            return str(status)
    return None


def _row_fulfilment_options(row: dict[str, Any]) -> list[FulfilmentOption]:
    raw = row.get("fulfilment_options")
    allowed = ("lusaka_delivery", "pickup_shop", "pickup_nationwide")
    if isinstance(raw, list):
        options = [option for option in allowed if option in raw]
        if options:
            return options  # type: ignore[return-value]
    return ["lusaka_delivery", "pickup_shop"]


def _to_listing_summary(row: dict[str, Any]) -> ListingSummary:
    return ListingSummary(
        id=str(row["id"]),
        title=_listing_title(row),
        price_ngwee=int(row["price_ngwee"]),
        compare_at_ngwee=(
            int(row["compare_at_ngwee"]) if row.get("compare_at_ngwee") is not None else None
        ),
        product_class=str(row.get("product_class") or "A"),  # type: ignore[arg-type]
        condition=str(row["condition"]),  # type: ignore[arg-type]
        sale_unit=str(row.get("sale_unit") or "each"),  # type: ignore[arg-type]
        unit_step_milli=int(row.get("unit_step_milli") or 1000),
        min_steps=int(row.get("min_steps") or 1),
        fulfilment_mode=str(row.get("fulfilment_mode") or "stocked"),  # type: ignore[arg-type]
        lead_time_days=(
            int(row["lead_time_days"]) if row.get("lead_time_days") is not None else None
        ),
        vendor_capacity_per_week=(
            int(row["vendor_capacity_per_week"])
            if row.get("vendor_capacity_per_week") is not None
            else None
        ),
        defect_notes=str(row["defect_notes"]) if row.get("defect_notes") else None,
        condition_detail=(str(row["condition_detail"]) if row.get("condition_detail") else None),
        fulfilment_options=_row_fulfilment_options(row),
        stock_mode=str(row["stock_mode"]),  # type: ignore[arg-type]
        stock_qty=int(row["stock_qty"]) if row.get("stock_qty") is not None else None,
        wholesale=bool(row.get("wholesale")),
        price_tiers=row.get("price_tiers") if isinstance(row.get("price_tiers"), list) else None,
        moq=int(row.get("moq") or 1),
        returnable=bool(row.get("returnable")),
        return_window_hours=(
            int(row["return_window_hours"]) if row.get("return_window_hours") is not None else None
        ),
        free_delivery=row.get("free_delivery") is True,
        weight_grams=int(row["weight_grams"]) if row.get("weight_grams") is not None else None,
        status=str(row["status"]),
        product_id=str(row["product_id"]) if row.get("product_id") else None,
        product_status=_row_product_status(row),
        images=_listing_images(row),
    )


def _load_listing(
    service_client: ServiceRoleClient,
    listing_id: str,
) -> dict[str, Any]:
    response = (
        service_client.client.table("vendor_listings")
        .select(
            "id, vendor_id, product_id, title_override, price_ngwee, compare_at_ngwee, "
            "product_class, condition, sale_unit, unit_step_milli, min_steps, "
            "fulfilment_mode, lead_time_days, vendor_capacity_per_week, defect_notes, "
            "condition_detail, fulfilment_options, "
            "stock_mode, stock_qty, wholesale, price_tiers, moq, returnable, "
            "return_window_hours, free_delivery, weight_grams, status, products(name, status), "
            "listing_images(id, listing_id, cloudinary_public_id, position)"
        )
        .eq("id", listing_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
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


_assert_listing_editable = assert_listing_editable


def _listing_has_open_orders(service_client: ServiceRoleClient, listing_id: str) -> bool:
    item_links = _rows(
        service_client.client.table("order_item_products")
        .select("order_item_id, order_items(order_id)")
        .eq("listing_id", listing_id)
        .execute()
    )
    order_ids: list[str] = []
    for link in item_links:
        order_items = link.get("order_items")
        if isinstance(order_items, dict):
            order_id = order_items.get("order_id")
            if order_id is not None:
                order_ids.append(str(order_id))
    if not order_ids:
        return False

    orders = _rows(
        service_client.client.table("orders")
        .select("id, status")
        .in_("id", sorted(set(order_ids)))
        .in_("status", sorted(OPEN_ORDER_STATUSES))
        .limit(1)
        .execute()
    )
    return bool(orders)


def _fetch_cart_lines_for_listing(
    service_client: ServiceRoleClient,
    listing_id: str,
) -> list[CartLineSnapshot]:
    rows = _rows(
        service_client.client.table("cart_items")
        .select("listing_id, qty, unit_price_ngwee, carts!inner(status)")
        .eq("listing_id", listing_id)
        .eq("carts.status", "active")
        .execute()
    )
    lines: list[CartLineSnapshot] = []
    for row in rows:
        carts = row.get("carts")
        if isinstance(carts, dict) and carts.get("status") != "active":
            continue
        lines.append(
            CartLineSnapshot(
                listing_id=str(row["listing_id"]),
                qty=int(row["qty"]),
                unit_price_ngwee=int(row["unit_price_ngwee"]),
            )
        )
    return lines


def _trigger_cart_revalidation(
    service_client: ServiceRoleClient,
    listing_id: str,
) -> CartRevalidationSummary:
    lines = _fetch_cart_lines_for_listing(service_client, listing_id)
    if not lines:
        return CartRevalidationSummary(triggered=True, affected_carts=0, has_changes=False)

    result: RevalidateResult = revalidate_lines(lines)
    return CartRevalidationSummary(
        triggered=True,
        affected_carts=len(lines),
        has_changes=result.has_changes,
    )


def _effective_update_value(
    body: ListingUpdateRequest,
    listing: dict[str, Any],
    field_name: str,
    default: Any = None,
) -> Any:
    if field_name in body.model_fields_set:
        return getattr(body, field_name)
    value = listing.get(field_name)
    return default if value is None else value


def _validate_strategy_listing(
    listing: dict[str, Any],
    body: ListingUpdateRequest,
) -> None:
    product_class = _effective_update_value(body, listing, "product_class", "A")
    if product_class in {"D", "E"} and listing.get("product_id") is not None:
        raise AppError(
            code="standalone_product_class_required",
            message="Class D and E listings must be standalone offers",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.standalone_required",
                "product_class": product_class,
            },
        )
    try:
        VendorListing(
            product_class=product_class,
            status=_effective_update_value(body, listing, "status", "draft"),
            condition=_effective_update_value(body, listing, "condition", "new"),
            sale_unit=_effective_update_value(body, listing, "sale_unit", "each"),
            unit_step_milli=_effective_update_value(body, listing, "unit_step_milli", 1000),
            min_steps=_effective_update_value(body, listing, "min_steps", 1),
            fulfilment_mode=_effective_update_value(body, listing, "fulfilment_mode", "stocked"),
            lead_time_days=_effective_update_value(body, listing, "lead_time_days"),
            vendor_capacity_per_week=_effective_update_value(
                body, listing, "vendor_capacity_per_week"
            ),
            stock_mode=_effective_update_value(body, listing, "stock_mode", "tracked"),
            stock_qty=_effective_update_value(body, listing, "stock_qty"),
            price_ngwee=_effective_update_value(body, listing, "price_ngwee"),
            wholesale=_effective_update_value(body, listing, "wholesale", False),
            moq=_effective_update_value(body, listing, "moq", 1),
            defect_notes=_effective_update_value(body, listing, "defect_notes"),
            evidence_images=[
                VendorListingEvidenceImage(cloudinary_public_id=image.cloudinary_public_id)
                for image in _listing_images(listing)
            ],
        )
    except ValidationError as exc:
        status = str(_effective_update_value(body, listing, "status", "draft"))
        fields = issues_from_validation_error(exc)
        error = listing_field_error(
            intent="publish" if status == "active" else "draft",
            fields=fields,
        )
        error.code = "listing_strategy_invalid"
        raise error from exc


def _apply_listing_update(
    service_client: ServiceRoleClient,
    listing_id: str,
    listing: dict[str, Any],
    body: ListingUpdateRequest,
    *,
    vendor: dict[str, Any],
) -> tuple[dict[str, Any], CartRevalidationSummary | None]:
    _assert_listing_editable(listing, listing_id=listing_id)

    if "stock_qty" in body.model_fields_set or any(
        field in body.model_fields_set and getattr(body, field) != listing.get(field, default)
        for field, default in (
            ("stock_mode", "tracked"),
            ("sale_unit", "each"),
            ("unit_step_milli", 1000),
            ("min_steps", 1),
            ("fulfilment_mode", "stocked"),
        )
    ):
        raise AppError(
            "stock.authority_required",
            "Use the intentional stock adjustment flow",
            409,
            {"message_key": "vendor.listings.manage.stock.authorityRequired"},
        )

    if body.price_tiers is not None:
        _validate_price_tiers_ordered(body.price_tiers)

    _validate_strategy_listing(listing, body)

    wholesale = body.wholesale if body.wholesale is not None else bool(listing.get("wholesale"))
    if wholesale:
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
        effective_tiers = (
            body.price_tiers
            if "price_tiers" in body.model_fields_set
            else listing.get("price_tiers")
        )
        if not effective_tiers:
            raise AppError(
                code="invalid_price_tiers",
                message="Wholesale listings require at least one valid price tier",
                http_status=422,
                details={"message_key": "vendor.listings.errors.invalid_tiers"},
            )

    stock_mode = body.stock_mode or str(listing.get("stock_mode"))
    stock_qty = body.stock_qty if body.stock_qty is not None else listing.get("stock_qty")
    if stock_mode == "tracked" and stock_qty is None:
        raise AppError(
            code="validation_error",
            message="stock_qty is required when stock_mode is tracked",
            http_status=422,
            details={"message_key": "vendor.listings.manage.errors.stock_qty_required"},
        )

    returnable = body.returnable if body.returnable is not None else bool(listing.get("returnable"))
    return_window = (
        body.return_window_hours
        if body.return_window_hours is not None
        else listing.get("return_window_hours")
    )
    if returnable and return_window is None:
        raise AppError(
            code="validation_error",
            message="return_window_hours is required when returnable is true",
            http_status=422,
            details={"message_key": "vendor.listings.manage.errors.return_window_required"},
        )

    update_payload: dict[str, Any] = {}
    if body.price_ngwee is not None:
        update_payload["price_ngwee"] = body.price_ngwee
    # model_fields_set (not `is not None`) so an explicit null clears the
    # compare-at price — i.e. ends a sale. Positive-discount is enforced below
    # and by the DB check constraint.
    if "compare_at_ngwee" in body.model_fields_set:
        update_payload["compare_at_ngwee"] = body.compare_at_ngwee
    if body.product_class is not None:
        update_payload["product_class"] = body.product_class
    if body.condition is not None:
        update_payload["condition"] = body.condition
    # The grade must always agree with the condition (DB parent check): new and
    # refurbished mirror it, used keeps a used_* grade (default used_good).
    effective_condition = body.condition or str(listing.get("condition") or "new")
    if body.condition is not None or body.condition_detail is not None:
        if effective_condition in {"new", "refurbished"}:
            update_payload["condition_detail"] = effective_condition
        else:
            current_detail = str(listing.get("condition_detail") or "")
            update_payload["condition_detail"] = body.condition_detail or (
                current_detail if current_detail.startswith("used_") else "used_good"
            )
    if body.fulfilment_options is not None:
        update_payload["fulfilment_options"] = list(body.fulfilment_options)
    if body.min_steps is not None:
        update_payload["min_steps"] = body.min_steps
    if body.fulfilment_mode is not None:
        update_payload["fulfilment_mode"] = body.fulfilment_mode
    if "lead_time_days" in body.model_fields_set:
        update_payload["lead_time_days"] = body.lead_time_days
    if "vendor_capacity_per_week" in body.model_fields_set:
        update_payload["vendor_capacity_per_week"] = body.vendor_capacity_per_week
    if "defect_notes" in body.model_fields_set:
        update_payload["defect_notes"] = body.defect_notes.strip() if body.defect_notes else None
    if body.wholesale is not None:
        update_payload["wholesale"] = body.wholesale
    if "price_tiers" in body.model_fields_set:
        update_payload["price_tiers"] = _serialize_price_tiers(body.price_tiers)
    if body.moq is not None:
        update_payload["moq"] = body.moq
    if body.returnable is not None:
        update_payload["returnable"] = body.returnable
    if body.return_window_hours is not None:
        update_payload["return_window_hours"] = body.return_window_hours
    if body.free_delivery is not None:
        update_payload["free_delivery"] = body.free_delivery
    if "weight_grams" in body.model_fields_set:
        update_payload["weight_grams"] = body.weight_grams
    if body.status is not None:
        update_payload["status"] = body.status

    if not update_payload:
        return listing, None

    old_price = int(listing["price_ngwee"])
    # Compare-at set on its own must still exceed the effective price (the new
    # price when it's changing, else the stored one) — a friendly 422 rather
    # than a raw DB constraint violation.
    new_compare_at = (
        update_payload["compare_at_ngwee"]
        if "compare_at_ngwee" in update_payload
        else listing.get("compare_at_ngwee")
    )
    # Only enforce the 2x cap when this edit touches the price or the compare-at, so
    # a legacy row never blocks an unrelated edit (e.g. stock).
    assert_compare_at_above_price(
        new_compare_at,
        int(update_payload.get("price_ngwee", old_price)),
        enforce_cap="compare_at_ngwee" in update_payload or "price_ngwee" in update_payload,
    )
    price_changed = (
        (body.price_ngwee is not None and int(body.price_ngwee) != old_price)
        or "price_tiers" in body.model_fields_set
        or (body.wholesale is not None and body.wholesale != bool(listing.get("wholesale")))
    )

    if update_payload.get("status") == "active" and str(listing.get("status")) != "active":
        # Activating (publish / un-pause) counts against the plan's active limit.
        enforce_publish_limit(
            load_vendor_cap_limits_by_id(service_client, str(vendor["id"]), vendor_row=vendor)
        )
    try:
        response = (
            service_client.client.table("vendor_listings")
            .update(update_payload)
            .eq("id", listing_id)
            .eq("vendor_id", str(vendor["id"]))
            .execute()
        )
    except Exception as exc:
        if is_plan_limit_db_error(exc):
            raise plan_limit_error(max_listings=None, active_listings=None, plan_key=None) from exc
        target_status = body.status or str(listing.get("status") or "draft")
        mapped = map_listing_db_error(
            exc, intent="publish" if target_status == "active" else "draft"
        )
        if mapped is not None:
            raise mapped from exc
        raise
    updated = _single_row(response)
    if updated is None:
        raise AppError(code="not_found", message="Listing not found", http_status=404)
    revalidation: CartRevalidationSummary | None = None
    if price_changed:
        revalidation = _trigger_cart_revalidation(service_client, listing_id)
    return updated, revalidation


class InReviewCountResponse(StrictModel):
    count: int


@router.get("/in-review-count", response_model=InReviewCountResponse)
def count_vendor_listings_in_review(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> InReviewCountResponse:
    """Active listings whose canonical product awaits moderation (home dashboard badge).

    The dashboard used to download the full listing list (images included) just to
    count these. Two narrow columns instead. Plain ``def`` so the blocking Supabase
    call runs in the threadpool rather than on the event loop.
    """
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    response = (
        service_client.client.table("vendor_listings")
        .select("id, status, products(status)")
        .eq("vendor_id", str(vendor["id"]))
        .eq("status", "active")
        .execute()
    )
    count = sum(1 for row in _rows(response) if _row_product_status(row) == "pending_moderation")
    return InReviewCountResponse(count=count)


@router.get("", response_model=list[ListingSummary])
def list_vendor_listings(
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[ListingSummary]:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    vendor_id = str(vendor["id"])

    response = (
        service_client.client.table("vendor_listings")
        .select(
            "id, vendor_id, product_id, title_override, price_ngwee, compare_at_ngwee, "
            "product_class, condition, sale_unit, unit_step_milli, min_steps, "
            "fulfilment_mode, lead_time_days, vendor_capacity_per_week, defect_notes, "
            "condition_detail, fulfilment_options, "
            "stock_mode, stock_qty, wholesale, price_tiers, moq, returnable, "
            "return_window_hours, free_delivery, weight_grams, status, products(name, status), "
            "listing_images(id, listing_id, cloudinary_public_id, position)"
        )
        .eq("vendor_id", vendor_id)
        .neq("status", "removed")
        .order("updated_at", desc=True)
        .execute()
    )
    return [_to_listing_summary(row) for row in _rows(response)]


@router.get("/{listing_id}", response_model=ListingSummary)
def get_vendor_listing(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ListingSummary:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, listing_id)
    _assert_listing_owned_by_vendor(listing, str(vendor["id"]), listing_id=listing_id)
    return _to_listing_summary(listing)


@router.patch("/{listing_id}", response_model=ListingUpdateResponse)
async def update_vendor_listing(
    listing_id: str,
    body: ListingUpdateRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    background_tasks: BackgroundTasks,
) -> ListingUpdateResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, listing_id)
    _assert_listing_owned_by_vendor(listing, str(vendor["id"]), listing_id=listing_id)

    guard = screen_listing(title=_listing_title(listing))
    if not guard.allowed:
        record_prohibited_listing_attempt(
            service_client.client,
            vendor_id=str(vendor["id"]),
            title=_listing_title(listing),
            reason=guard.reason or "keyword",
            matched=guard.matched,
            reporter_user_id=current_user.id,
            listing_id=listing_id,
        )
        raise AppError(
            code="prohibited_listing",
            message="Listing contains a prohibited category or keyword",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.submitFailed",
                "reason": guard.reason,
                "matched": guard.matched,
            },
        )

    updated, revalidation = _apply_listing_update(
        service_client,
        listing_id,
        listing,
        body,
        vendor=vendor,
    )
    refreshed = _load_listing(service_client, listing_id)
    background_tasks.add_task(
        revalidate_listing_change,
        service_client,
        listing_id=listing_id,
        product_id=str(listing.get("product_id") or "") or None,
    )
    return ListingUpdateResponse(
        listing=_to_listing_summary(refreshed if refreshed else updated),
        cart_revalidation=revalidation,
    )


@router.get("/{listing_id}/stock")
async def get_listing_stock(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> dict[str, Any]:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, listing_id)
    _assert_listing_owned_by_vendor(listing, str(vendor["id"]), listing_id=listing_id)
    return stock_context(service_client, listing, str(vendor["id"]))


def _stock_owner(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> tuple[str, str]:
    # Preserve owner denial before validating the adjustment body, including old
    # clients. A foreign listing must never reach the stock mutation authority.
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, listing_id)
    _assert_listing_owned_by_vendor(listing, str(vendor["id"]), listing_id=listing_id)
    # A removed listing keeps its row for order history but takes no stock moves.
    _assert_listing_editable(listing, listing_id=listing_id)
    return str(vendor["id"]), current_user.id


@router.patch("/{listing_id}/stock")
async def adjust_listing_stock(
    listing_id: str,
    body: StockAdjustRequest,
    owner: Annotated[tuple[str, str], Depends(_stock_owner)],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    # RPC rechecks owner, location, units and current mode under locks. Never
    # precompute an absolute replacement or mutate reservations in this router.
    result = adjust_stock(
        service_client,
        p_actor_id=owner[1],
        p_vendor_id=owner[0],
        p_listing_id=listing_id,
        p_location_id=body.location_id,
        p_operation_id=body.operation_id,
        p_delta=body.delta,
        p_reason=body.reason,
        p_sale_unit=body.sale_unit,
        p_unit_step_milli=body.unit_step_milli,
    )
    background_tasks.add_task(
        revalidate_listing_change, service_client, listing_id=listing_id, product_id=None
    )
    return result


@router.post("/{listing_id}/pause", response_model=ListingUpdateResponse)
async def pause_vendor_listing(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    background_tasks: BackgroundTasks,
) -> ListingUpdateResponse:
    return await update_vendor_listing(
        listing_id,
        ListingUpdateRequest(status="paused"),
        current_user,
        service_client,
        background_tasks,
    )


@router.post("/{listing_id}/unpause", response_model=ListingUpdateResponse)
async def unpause_vendor_listing(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    background_tasks: BackgroundTasks,
) -> ListingUpdateResponse:
    return await update_vendor_listing(
        listing_id,
        ListingUpdateRequest(status="active"),
        current_user,
        service_client,
        background_tasks,
    )


@router.delete("/{listing_id}", response_model=ListingDeleteResponse)
def delete_vendor_listing(
    listing_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ListingDeleteResponse:
    vendor = _load_vendor_for_owner(service_client, current_user.id)
    listing = _load_listing(service_client, listing_id)
    _assert_listing_owned_by_vendor(listing, str(vendor["id"]), listing_id=listing_id)

    if _listing_has_open_orders(service_client, listing_id):
        response = (
            service_client.client.table("vendor_listings")
            .update({"status": "paused"})
            .eq("id", listing_id)
            .execute()
        )
        updated = _single_row(response)
        status = str(updated.get("status", "paused")) if updated else "paused"
        return ListingDeleteResponse(
            listing_id=listing_id,
            deleted=False,
            paused_instead=True,
            status=status,
            message_key="vendor.listings.manage.delete.paused_instead",
        )

    response = (
        service_client.client.table("vendor_listings")
        .update({"status": "removed"})
        .eq("id", listing_id)
        .execute()
    )
    updated = _single_row(response)
    status = str(updated.get("status", "removed")) if updated else "removed"
    return ListingDeleteResponse(
        listing_id=listing_id,
        deleted=True,
        paused_instead=False,
        status=status,
        message_key="vendor.listings.manage.delete.removed",
    )
