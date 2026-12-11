from __future__ import annotations

import logging
import re
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Annotated, Any, Literal, Protocol

from app.core.local_ttl import get_local, set_local
from app.core.upstream import UpstreamFailureKind, log_upstream_failure
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.cart.store import fetch_listing
from app.services.db_chunk import chunked_in_query
from app.services.inventory.location_stock import (
    fetch_branch_stock_rows,
    is_branch_tracked,
)
from app.services.listings.availability import is_listing_available
from app.services.listings.demo import (
    fetch_demo_listing_ids,
    fetch_demo_only_vendor_ids,
    is_non_genuine_public_id,
)
from app.services.listings.variants import (
    ListingVariantSet,
    effective_price_ngwee,
    load_variant_sets,
    variant_available_qty,
    variant_in_stock,
)
from app.services.vendor_plans.canonical_photos import (
    load_canonical_images,
    merge_listing_gallery,
)
from app.services.vendor_plans.resolver import shared_photos_enabled
from fastapi import APIRouter, Depends, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

#: Same budget as the PLP: price/stock may lag by at most ~30s (+60s while revalidating).
PUBLIC_PRODUCT_CACHE_CONTROL = "public, s-maxage=30, stale-while-revalidate=60"
#: Process-local memo of the anonymous product read models. Checkout and cart never read it.
PUBLIC_PRODUCT_LOCAL_TTL_SECONDS = 30.0

router = APIRouter(prefix="/products", tags=["products"])

#: Independent PostgREST reads for one product page run side by side (each is a network
#: round trip; they used to run back to back). Bounded and shared across requests.
#: Each uncached PDP fans out five jobs; related-rails calls ``build_product_detail`` too,
#: so size for at least two overlapping uncached PDPs without queueing (5×2=10).
_FANOUT = ThreadPoolExecutor(max_workers=16, thread_name_prefix="pdp-fanout")
#: Wall-clock cap per fanned-out read — the handler must fail fast, not hang the worker.
_FANOUT_RESULT_TIMEOUT_SECONDS = 15.0

def _fanout_result[FanoutT](future: Future[FanoutT]) -> FanoutT:
    try:
        return future.result(timeout=_FANOUT_RESULT_TIMEOUT_SECONDS)
    except FuturesTimeoutError as exc:
        log_upstream_failure(
            dependency="postgrest",
            failure_kind=UpstreamFailureKind.TIMEOUT,
        )
        raise AppError(
            "product.read_timeout",
            "Product details are temporarily unavailable",
            504,
        ) from exc


def _cancel_fanout_futures(*futures: Future[Any]) -> None:
    for future in futures:
        future.cancel()

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


class _ServiceClient(Protocol):
    """Structural type for the service-role client provided by get_supabase_client.

    Declared locally so this module stays outside the service-role import
    allowlist (get_supabase_client / app.deps owns that import).
    """

    @property
    def client(self) -> Any: ...


logger = logging.getLogger(__name__)

MAX_GALLERY_IMAGES = 8


class ProductImageResponse(BaseModel):
    public_id: str
    position: int
    listing_id: str
    # "canonical" = shared product photo (flag `shared_canonical_photos`); its
    # listing_id is the page's primary listing so existing clients keep working.
    source: Literal["listing", "canonical"] = "listing"


class VendorLocationResponse(BaseModel):
    landmark: str
    lat: float
    lng: float


class VendorSummaryResponse(BaseModel):
    id: str
    slug: str
    display_name: str
    preferred_badge: bool
    rating_avg: float | None = None
    rating_count: int = 0
    location: VendorLocationResponse | None = None
    verified: bool = False
    member_since: str | None = None


class OptionValueResponse(BaseModel):
    id: str
    label: str
    swatch_hex: str | None = None


class OptionGroupResponse(BaseModel):
    id: str
    name: str
    #: "swatch" renders colour chips, "pill" renders text pills (sizes, storage).
    display: str = "pill"
    values: list[OptionValueResponse] = Field(default_factory=list)


class VariantResponse(BaseModel):
    id: str
    sku: str | None = None
    option_value_ids: list[str] = Field(default_factory=list)
    #: Effective unit price in ngwee (override, or the listing price).
    price_ngwee: int
    compare_at_ngwee: int | None = None
    #: Own stock; None when the variant is not stock-limited separately.
    stock_qty: int | None = None
    in_stock: bool
    image_public_id: str | None = None


class ListingResponse(BaseModel):
    id: str
    title: str
    price_ngwee: int
    condition: str
    product_class: str = "A"
    sale_unit: str = "each"
    unit_step_milli: int = 1000
    min_steps: int = 1
    stock_mode: str
    stock_qty: int | None = None
    moq: int = 1
    wholesale: bool = False
    in_stock: bool
    fulfilment_mode: str = "stocked"
    lead_time_days: int | None = None
    vendor_capacity_per_week: int | None = None
    defect_notes: str | None = None
    vendor: VendorSummaryResponse
    images: list[ProductImageResponse] = Field(default_factory=list)
    option_groups: list[OptionGroupResponse] = Field(default_factory=list)
    #: Active variants only; archived ones are never offered.
    variants: list[VariantResponse] = Field(default_factory=list)


class ProductDetailResponse(BaseModel):
    id: str
    name: str
    slug: str
    brand: str | None = None
    description: str | None = None
    spec: dict[str, Any] = Field(default_factory=dict)
    category_id: str
    images: list[ProductImageResponse] = Field(default_factory=list)
    listings: list[ListingResponse] = Field(default_factory=list)
    listing_count: int = 0


class RelatedProductItem(BaseModel):
    listing_id: str | None = None
    vendor_name: str | None = None
    slug: str
    name: str
    image_public_id: str | None = None
    from_price_ngwee: int | None = None


class RelatedProductsResponse(BaseModel):
    product_slug: str
    items: list[RelatedProductItem] = Field(default_factory=list)


class RelatedProductRailsResponse(BaseModel):
    product_slug: str
    listing_id: str | None = None
    vendor_name: str | None = None
    same_vendor: list[RelatedProductItem] = Field(default_factory=list)
    same_category: list[RelatedProductItem] = Field(default_factory=list)


RELATED_LIMIT = 8


def _parse_spec(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {}


def _listing_title(row: dict[str, Any], product_name: str) -> str:
    override = row.get("title_override")
    if isinstance(override, str) and override.strip():
        return override.strip()
    return product_name


def _vendor_is_verified(row: dict[str, Any]) -> bool:
    """Same trust signal as catalogue search / directory storefronts."""
    if row.get("preferred_badge"):
        return True
    tier = row.get("kyc_tier")
    return isinstance(tier, int) and not isinstance(tier, bool) and tier >= 2


def _vendor_member_since(row: dict[str, Any]) -> str | None:
    created = row.get("created_at")
    if not isinstance(created, str) or not created.strip():
        return None
    return created.split("T", maxsplit=1)[0]


def _parse_vendor_row(
    row: dict[str, Any],
    *,
    rating_avg: float | None,
    rating_count: int,
) -> VendorSummaryResponse:
    locations = row.get("vendor_locations")
    location_row: dict[str, Any] | None = None
    if isinstance(locations, list) and locations:
        first = locations[0]
        if isinstance(first, dict):
            location_row = first

    location: VendorLocationResponse | None = None
    if location_row is not None:
        location = VendorLocationResponse(
            landmark=str(location_row.get("landmark") or ""),
            lat=float(location_row.get("lat") or 0),
            lng=float(location_row.get("lng") or 0),
        )

    return VendorSummaryResponse(
        id=str(row["id"]),
        slug=str(row["slug"]),
        display_name=str(row["display_name"]),
        preferred_badge=bool(row.get("preferred_badge")),
        rating_avg=rating_avg,
        rating_count=rating_count,
        location=location,
        verified=_vendor_is_verified(row),
        member_since=_vendor_member_since(row),
    )


def _aggregate_vendor_ratings(
    client: Any,
    vendor_ids: list[str],
) -> dict[str, tuple[float | None, int]]:
    if not vendor_ids:
        return {}

    listings_response = (
        client.table("vendor_listings")
        .select("id, vendor_id")
        .in_("vendor_id", vendor_ids)
        .eq("status", "active")
        .execute()
    )
    listing_rows = listings_response.data or []
    listing_ids = [str(row["id"]) for row in listing_rows if row.get("id")]
    listing_vendor = {
        str(row["id"]): str(row["vendor_id"]) for row in listing_rows if row.get("id")
    }

    if not listing_ids:
        return {vendor_id: (None, 0) for vendor_id in vendor_ids}

    order_items_response = (
        client.table("order_item_products")
        .select("order_item_id, listing_id")
        .in_("listing_id", listing_ids)
        .execute()
    )
    order_item_rows = order_items_response.data or []
    order_item_ids = [
        str(row["order_item_id"]) for row in order_item_rows if row.get("order_item_id")
    ]
    order_item_vendor: dict[str, str] = {}
    for row in order_item_rows:
        listing_id = row.get("listing_id")
        order_item_id = row.get("order_item_id")
        if listing_id and order_item_id:
            vendor_id = listing_vendor.get(str(listing_id))
            if vendor_id:
                order_item_vendor[str(order_item_id)] = vendor_id

    if not order_item_ids:
        return {vendor_id: (None, 0) for vendor_id in vendor_ids}

    reviews_response = (
        client.table("reviews")
        .select("order_item_id, rating")
        .in_("order_item_id", order_item_ids)
        .eq("status", "published")
        .execute()
    )
    review_rows = reviews_response.data or []

    totals: dict[str, list[int]] = {vendor_id: [] for vendor_id in vendor_ids}
    for review in review_rows:
        order_item_id = review.get("order_item_id")
        rating = review.get("rating")
        if order_item_id is None or rating is None:
            continue
        vendor_id = order_item_vendor.get(str(order_item_id))
        if vendor_id and vendor_id in totals:
            totals[vendor_id].append(int(rating))

    result: dict[str, tuple[float | None, int]] = {}
    for vendor_id in vendor_ids:
        ratings = totals.get(vendor_id, [])
        if not ratings:
            result[vendor_id] = (None, 0)
        else:
            result[vendor_id] = (round(sum(ratings) / len(ratings), 1), len(ratings))
    return result


def _collect_images(
    listing_rows: list[dict[str, Any]],
    images_by_listing: dict[str, list[dict[str, Any]]],
    *,
    primary_listing_id: str | None,
) -> list[ProductImageResponse]:
    ordered_listing_ids: list[str] = []
    if primary_listing_id:
        ordered_listing_ids.append(primary_listing_id)
    for row in sorted(listing_rows, key=lambda item: int(item.get("price_ngwee") or 0)):
        listing_id = str(row["id"])
        if listing_id not in ordered_listing_ids:
            ordered_listing_ids.append(listing_id)

    seen: set[str] = set()
    images: list[ProductImageResponse] = []
    for listing_id in ordered_listing_ids:
        for image_row in sorted(
            images_by_listing.get(listing_id, []),
            key=lambda item: int(item.get("position") or 0),
        ):
            public_id = str(image_row.get("cloudinary_public_id") or "")
            if not public_id or public_id in seen:
                continue
            seen.add(public_id)
            images.append(
                ProductImageResponse(
                    public_id=public_id,
                    position=int(image_row.get("position") or len(images) + 1),
                    listing_id=listing_id,
                )
            )
            if len(images) >= MAX_GALLERY_IMAGES:
                return images
    return images


def _canonical_public_ids(client: Any, product_id: str) -> list[str]:
    """Shared canonical photos for the PDP, or [] when the flag is off.

    Fail-soft: the PDP must render from listing photos if this read fails.
    """
    if not shared_photos_enabled(client):
        return []
    try:
        return load_canonical_images(client, [product_id]).get(product_id, [])
    except Exception:
        logger.warning("canonical product photos unavailable", exc_info=True)
        return []


def _merge_canonical_gallery(
    canonical_public_ids: list[str],
    listing_gallery: list[ProductImageResponse],
    *,
    primary_listing_id: str,
) -> list[ProductImageResponse]:
    """Canonical photos lead the PDP gallery; listing photos fill the rest (≤8)."""
    merged: list[ProductImageResponse] = []
    seen: set[str] = set()
    for public_id in canonical_public_ids:
        if public_id in seen:
            continue
        seen.add(public_id)
        merged.append(
            ProductImageResponse(
                public_id=public_id,
                position=len(merged) + 1,
                listing_id=primary_listing_id,
                source="canonical",
            )
        )
    for image in listing_gallery:
        if image.public_id in seen:
            continue
        seen.add(image.public_id)
        merged.append(image.model_copy(update={"position": len(merged) + 1}))
    return merged[:MAX_GALLERY_IMAGES]


def _maybe_single_row(response: Any) -> dict[str, Any] | None:
    """Normalize postgrest ``maybe_single().execute()`` empty results.

    In postgrest-py 2.x, zero rows return ``None`` (not a response with
    ``data=None``). Accessing ``.data`` on that ``None`` raised and became an
    unhandled 500 for every missing product — including search UUID deep-links.
    """
    if response is None:
        return None
    data = getattr(response, "data", None)
    return data if isinstance(data, dict) else None


def _fetch_product_by_slug(client: Any, slug: str) -> dict[str, Any] | None:
    response = (
        client.table("products")
        .select("id, name, slug, brand, description, spec, category_id, status, merged_into_id")
        .eq("slug", slug)
        .maybe_single()
        .execute()
    )
    return _maybe_single_row(response)


def _fetch_product_by_id(client: Any, product_id: str) -> dict[str, Any] | None:
    response = (
        client.table("products")
        .select("id, name, slug, brand, description, spec, category_id, status, merged_into_id")
        .eq("id", product_id)
        .maybe_single()
        .execute()
    )
    return _maybe_single_row(response)


def _fetch_canonical_slug(client: Any, product_id: str) -> str | None:
    response = (
        client.table("products")
        .select("slug")
        .eq("id", product_id)
        .eq("status", "active")
        .maybe_single()
        .execute()
    )
    row = _maybe_single_row(response)
    if row is not None and row.get("slug"):
        return str(row["slug"])
    return None


def _fetch_product_slug_for_listing(client: Any, listing_id: str) -> str | None:
    response = (
        client.table("vendor_listings")
        .select("id, status, products!inner(slug, status)")
        .eq("id", listing_id)
        .maybe_single()
        .execute()
    )
    row = _maybe_single_row(response)
    if row is None or str(row.get("status") or "") != "active":
        return None
    product = row.get("products")
    if isinstance(product, list):
        product = product[0] if product else None
    if not isinstance(product, dict):
        return None
    if str(product.get("status") or "") != "active":
        return None
    slug = product.get("slug")
    return str(slug) if slug else None


def _resolve_uuid_to_product_slug(client: Any, value: str) -> str | None:
    """Map a product or listing UUID to the canonical public product slug."""
    product = _fetch_product_by_id(client, value)
    if product is not None:
        status = str(product.get("status") or "")
        if status == "active" and product.get("slug"):
            return str(product["slug"])
        if status == "merged":
            merged_into_id = product.get("merged_into_id")
            if merged_into_id:
                return _fetch_canonical_slug(client, str(merged_into_id))
        return None
    return _fetch_product_slug_for_listing(client, value)


def _variant_payload(
    row: dict[str, Any], variant_set: ListingVariantSet | None
) -> tuple[list[OptionGroupResponse], list[VariantResponse]]:
    if variant_set is None or not variant_set.requires_variant:
        return [], []
    groups = [
        OptionGroupResponse(
            id=group.id,
            name=group.name,
            display=group.display,
            values=[
                OptionValueResponse(id=value.id, label=value.label, swatch_hex=value.swatch_hex)
                for value in group.values
            ],
        )
        for group in variant_set.groups
    ]
    variants = [
        VariantResponse(
            id=variant.id,
            sku=variant.sku,
            option_value_ids=list(variant.option_value_ids),
            price_ngwee=effective_price_ngwee(row, variant),
            compare_at_ngwee=variant.compare_at_ngwee,
            stock_qty=variant_available_qty(row, variant),
            in_stock=variant_in_stock(row, variant),
            image_public_id=variant.image_public_id,
        )
        for variant in variant_set.active_variants
    ]
    return groups, variants


def build_product_detail(
    client: Any,
    slug: str,
) -> ProductDetailResponse | RedirectResponse:
    product = _fetch_product_by_slug(client, slug)
    if product is None and _UUID_RE.match(slug):
        # Compatibility for callers that still pass a product/listing UUID.
        # Return the product JSON (200) — do NOT 301. Programmatic clients
        # (createApiClient, scripts) treat non-2xx redirects as failure and
        # would lose the payload. Merged-slug 301 below is unchanged.
        canonical = _resolve_uuid_to_product_slug(client, slug)
        if not canonical:
            raise AppError("product.not_found", "Product not found", 404)
        product = _fetch_product_by_slug(client, canonical)
    if product is None:
        raise AppError("product.not_found", "Product not found", 404)

    status = str(product.get("status") or "")
    if status == "merged":
        merged_into_id = product.get("merged_into_id")
        if merged_into_id:
            canonical_slug = _fetch_canonical_slug(client, str(merged_into_id))
            if canonical_slug:
                return RedirectResponse(
                    url=f"/products/{canonical_slug}",
                    status_code=301,
                )
        raise AppError("product.not_found", "Product not found", 404)

    if status != "active":
        raise AppError("product.not_found", "Product not found", 404)

    product_id = str(product["id"])
    product_name = str(product["name"])

    canonical_future = _FANOUT.submit(_canonical_public_ids, client, product_id)
    listings_response = (
        client.table("vendor_listings")
        .select(
            "id, title_override, price_ngwee, condition, product_class, stock_mode, stock_qty, "
            "moq, wholesale, status, sale_unit, unit_step_milli, min_steps, "
            "fulfilment_mode, lead_time_days, vendor_capacity_per_week, defect_notes, "
            "vendors!inner("
            "id, slug, display_name, preferred_badge, status, kyc_tier, created_at, "
            "vendor_locations(landmark, lat, lng)"
            ")"
        )
        .eq("product_id", product_id)
        .eq("status", "active")
        .eq("vendors.status", "active")
        .order("price_ngwee")
        .execute()
    )
    listing_rows = listings_response.data or []
    # Wholesale prices live only in the vendor app: wholesale listings never
    # reach the customer product page (gallery, vendor comparison, count).
    retail_rows = [row for row in listing_rows if not row.get("wholesale")]
    # When the filter empties the page, the product is wholesale-only and must
    # be indistinguishable from one that does not exist (D36): a listing-less
    # page would confirm the product is real and merely withheld.
    if listing_rows and not retail_rows:
        canonical_future.cancel()
        raise AppError("product.not_found", "Product not found", 404)
    listing_rows = retail_rows

    listing_ids = [str(row["id"]) for row in listing_rows if row.get("id")]
    all_vendor_ids = list(
        dict.fromkeys(
            str(row["vendors"]["id"])
            for row in listing_rows
            if isinstance(row.get("vendors"), dict) and row["vendors"].get("id")
        )
    )

    def _load_images() -> list[dict[str, Any]]:
        if not listing_ids:
            return []
        return chunked_in_query(
            listing_ids,
            run=lambda chunk: (
                client.table("listing_images")
                .select("listing_id, cloudinary_public_id, position")
                .in_("listing_id", chunk)
                .order("position")
                .execute()
            ),
        )

    # Everything below depends only on the (already fetched) listing set, so the reads run
    # together. Images/variants/ratings are fetched for all retail listings and the demo
    # filter is applied afterwards: a demo listing's extra rows are simply dropped.
    demo_future = _FANOUT.submit(fetch_demo_listing_ids, client, listing_ids)
    images_future = _FANOUT.submit(_load_images)
    ratings_future = _FANOUT.submit(_aggregate_vendor_ratings, client, all_vendor_ids)
    variants_future = _FANOUT.submit(load_variant_sets, client, listing_ids)
    fanout_futures = (
        canonical_future,
        demo_future,
        images_future,
        ratings_future,
        variants_future,
    )

    try:
        # D25 / VC-P06: hide demo seed inventory on the public PDP. When every
        # active listing is demo, hide the product (demo only on demo routes).
        demo_listing_ids = _fanout_result(demo_future)
        if demo_listing_ids:
            remaining = [
                row for row in listing_rows if str(row.get("id") or "") not in demo_listing_ids
            ]
            if listing_rows and not remaining:
                raise AppError("product.not_found", "Product not found", 404)
            listing_rows = remaining
            listing_ids = [str(row["id"]) for row in listing_rows if row.get("id")]

        images_by_listing: dict[str, list[dict[str, Any]]] = {
            listing_id: [] for listing_id in listing_ids
        }
        for image_row in _fanout_result(images_future):
            listing_id = str(image_row.get("listing_id") or "")
            if listing_id in images_by_listing:
                images_by_listing[listing_id].append(image_row)

        vendor_ratings = _fanout_result(ratings_future)
        variant_sets = _fanout_result(variants_future)

        primary_listing_id = str(listing_rows[0]["id"]) if listing_rows else None
        gallery_images = _collect_images(
            listing_rows,
            images_by_listing,
            primary_listing_id=primary_listing_id,
        )
        canonical_public_ids = _fanout_result(canonical_future)
    except BaseException:
        _cancel_fanout_futures(*fanout_futures)
        raise

    if canonical_public_ids:
        gallery_images = _merge_canonical_gallery(
            canonical_public_ids, gallery_images, primary_listing_id=primary_listing_id or ""
        )

    listings: list[ListingResponse] = []
    for row in listing_rows:
        listing_id = str(row["id"])
        vendor_raw = row.get("vendors")
        if not isinstance(vendor_raw, dict):
            continue

        vendor_id = str(vendor_raw["id"])
        rating_avg, rating_count = vendor_ratings.get(vendor_id, (None, 0))
        stock_mode = str(row.get("stock_mode") or "tracked")
        stock_qty = row.get("stock_qty")
        parsed_stock_qty = int(stock_qty) if stock_qty is not None else None
        product_class = str(row.get("product_class") or "A")
        fulfilment_mode = str(row.get("fulfilment_mode") or "stocked")
        lead_time_days = row.get("lead_time_days")
        parsed_lead_time = int(lead_time_days) if lead_time_days is not None else None
        capacity = row.get("vendor_capacity_per_week")
        parsed_capacity = int(capacity) if capacity is not None else None
        min_steps = int(row.get("min_steps") or 1)
        moq = int(row.get("moq") or 1)

        listing_images = [
            ProductImageResponse(
                public_id=str(image_row["cloudinary_public_id"]),
                position=int(image_row.get("position") or 1),
                listing_id=listing_id,
            )
            for image_row in sorted(
                images_by_listing.get(listing_id, []),
                key=lambda item: int(item.get("position") or 0),
            )
            if image_row.get("cloudinary_public_id")
        ][:MAX_GALLERY_IMAGES]
        if canonical_public_ids:
            # Own photos always show; canonical ones fill the free slots (≤8).
            merged = merge_listing_gallery(
                [image.public_id for image in listing_images],
                canonical_public_ids,
                cap=MAX_GALLERY_IMAGES,
            )
            listing_images = [
                ProductImageResponse(
                    public_id=public_id,
                    position=index + 1,
                    listing_id=listing_id,
                    source=source,
                )
                for index, (public_id, source) in enumerate(merged)
            ]
        option_groups, variants = _variant_payload(row, variant_sets.get(listing_id))
        listing_in_stock = is_listing_available(
            stock_mode,
            parsed_stock_qty,
            min_steps=min_steps,
            moq=moq,
            product_class=product_class,
            fulfilment_mode=fulfilment_mode,
            vendor_capacity_per_week=parsed_capacity,
        )
        if variants:
            listing_in_stock = listing_in_stock and any(variant.in_stock for variant in variants)

        listings.append(
            ListingResponse(
                id=listing_id,
                title=_listing_title(row, product_name),
                price_ngwee=int(row["price_ngwee"]),
                condition=str(row.get("condition") or "new"),
                product_class=product_class,
                sale_unit=str(row.get("sale_unit") or "each"),
                unit_step_milli=int(row.get("unit_step_milli") or 1000),
                min_steps=min_steps,
                stock_mode=stock_mode,
                stock_qty=parsed_stock_qty,
                moq=moq,
                wholesale=bool(row.get("wholesale")),
                in_stock=listing_in_stock,
                fulfilment_mode=fulfilment_mode,
                lead_time_days=parsed_lead_time,
                vendor_capacity_per_week=parsed_capacity,
                defect_notes=(str(row["defect_notes"]) if row.get("defect_notes") else None),
                vendor=_parse_vendor_row(
                    vendor_raw,
                    rating_avg=rating_avg,
                    rating_count=rating_count,
                ),
                images=listing_images,
                option_groups=option_groups,
                variants=variants,
            )
        )

    return ProductDetailResponse(
        id=product_id,
        name=product_name,
        slug=str(product["slug"]),
        brand=product.get("brand"),
        description=(
            str(product["description"]).strip()
            if isinstance(product.get("description"), str) and product["description"].strip()
            else None
        ),
        spec=_parse_spec(product.get("spec")),
        category_id=str(product["category_id"]),
        images=gallery_images,
        listings=listings,
        listing_count=len(listings),
    )


def _shoppable_related_items(
    client: Any,
    sibling_by_id: dict[str, dict[str, Any]],
    *,
    retail_available_only: bool = False,
    vendor_id: str | None = None,
) -> dict[str, RelatedProductItem]:
    """Map each sibling product-id to a card, keeping only shoppable ones.

    A product is shoppable when it has at least one active listing from an active
    vendor; its cheapest such listing supplies the price and image.
    """
    if not sibling_by_id:
        return {}

    sibling_ids = list(sibling_by_id.keys())
    listings_query = (
        client.table("vendor_listings")
        .select(
            "id, product_id, vendor_id, price_ngwee, status, wholesale, stock_mode, stock_qty, "
            "min_steps, moq, product_class, fulfilment_mode, vendor_capacity_per_week, "
            "vendors!inner(id, display_name, status)"
        )
        .in_("product_id", sibling_ids)
        .eq("status", "active")
        .eq("vendors.status", "active")
        .order("price_ngwee")
    )
    if vendor_id is not None:
        listings_query = listings_query.eq("vendor_id", vendor_id)
    if retail_available_only:
        listings_query = listings_query.eq("wholesale", False)
    listings_response = listings_query.execute()
    listing_rows = list(listings_response.data or [])
    all_listing_ids = [str(row["id"]) for row in listing_rows if row.get("id")]
    demo_listing_ids = fetch_demo_listing_ids(client, all_listing_ids)
    vendor_ids = sorted(
        {str(row["vendor_id"]) for row in listing_rows if row.get("vendor_id") is not None}
    )
    demo_vendor_ids = fetch_demo_only_vendor_ids(client, vendor_ids)

    # Cheapest active *non-demo* listing per product (rows arrive price-ascending).
    cheapest_by_product: dict[str, dict[str, Any]] = {}
    for listing_row in listing_rows:
        listing_id = str(listing_row.get("id") or "")
        if listing_id in demo_listing_ids:
            continue
        if str(listing_row.get("vendor_id") or "") in demo_vendor_ids:
            continue
        vendor = listing_row.get("vendors") or {}
        if vendor_id is not None and str(listing_row.get("vendor_id")) != vendor_id:
            continue
        if retail_available_only and (
            listing_row.get("status") != "active"
            or vendor.get("status") != "active"
            or listing_row.get("wholesale")
            or int(listing_row.get("price_ngwee") or 0) <= 0
            or not is_listing_available(
                str(listing_row.get("stock_mode") or ""),
                listing_row.get("stock_qty"),
                min_steps=int(listing_row.get("min_steps") or 1),
                moq=int(listing_row.get("moq") or 1),
                product_class=str(listing_row.get("product_class") or "A"),
                fulfilment_mode=str(listing_row.get("fulfilment_mode") or "stocked"),
                vendor_capacity_per_week=listing_row.get("vendor_capacity_per_week"),
            )
        ):
            continue
        pid = str(listing_row.get("product_id") or "")
        if pid and pid in sibling_by_id and pid not in cheapest_by_product:
            cheapest_by_product[pid] = listing_row

    if not cheapest_by_product:
        return {}

    listing_ids = [str(row["id"]) for row in cheapest_by_product.values() if row.get("id")]
    image_by_listing: dict[str, str] = {}
    if listing_ids:
        image_rows = chunked_in_query(
            listing_ids,
            run=lambda chunk: (
                client.table("listing_images")
                .select("listing_id, cloudinary_public_id, position")
                .in_("listing_id", chunk)
                .order("position")
                .execute()
            ),
        )
        for image_row in image_rows:
            listing_id = str(image_row.get("listing_id") or "")
            public_id = image_row.get("cloudinary_public_id")
            if (
                listing_id
                and listing_id not in image_by_listing
                and isinstance(public_id, str)
                and public_id
                and not is_non_genuine_public_id(public_id)
            ):
                image_by_listing[listing_id] = public_id

    items: dict[str, RelatedProductItem] = {}
    for pid, listing_row in cheapest_by_product.items():
        sibling = sibling_by_id[pid]
        listing_id = str(listing_row.get("id") or "")
        items[pid] = RelatedProductItem(
            listing_id=listing_id,
            vendor_name=(listing_row.get("vendors") or {}).get("display_name"),
            slug=str(sibling.get("slug") or ""),
            name=str(sibling.get("name") or ""),
            image_public_id=image_by_listing.get(listing_id),
            from_price_ngwee=int(listing_row.get("price_ngwee") or 0),
        )
    return items


def _curated_related_items(
    client: Any,
    product_id: str,
    *,
    limit: int,
) -> list[RelatedProductItem]:
    """Admin-curated related products (in curated order), shoppable subset only."""
    relations_response = (
        client.table("product_relations")
        .select("related_product_id, position")
        .eq("product_id", product_id)
        .order("position")
        .execute()
    )
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for row in relations_response.data or []:
        rid = str(row.get("related_product_id") or "")
        if rid and rid not in seen:
            seen.add(rid)
            ordered_ids.append(rid)
    if not ordered_ids:
        return []

    products_response = (
        client.table("products")
        .select("id, name, slug, status")
        .in_("id", ordered_ids)
        .eq("status", "active")
        .execute()
    )
    sibling_by_id = {str(row["id"]): row for row in (products_response.data or []) if row.get("id")}
    item_map = _shoppable_related_items(client, sibling_by_id)
    # Preserve the admin's curated order; drop any that aren't shoppable.
    items = [item_map[pid] for pid in ordered_ids if pid in item_map]
    return items[:limit]


def build_related_products(
    client: Any,
    slug: str,
    *,
    limit: int = RELATED_LIMIT,
) -> RelatedProductsResponse:
    """Related products for the PDP rail.

    Prefers admin-curated relations (``product_relations``, in curated order);
    when none exist, falls back to other active, shoppable products in the same
    canonical category (excluding this product), cheapest first. Only products
    with an active listing from an active vendor are shown, so every card links
    to something buyable.

    Scale note: the category fallback scans the category's active products in one
    pass — fine at launch size; a huge category would want a precomputed feed.
    """
    product = _fetch_product_by_slug(client, slug)
    if product is None or str(product.get("status") or "") != "active":
        raise AppError("product.not_found", "Product not found", 404)

    product_id = str(product["id"])

    # 1) Admin-curated relations take precedence when present.
    curated = _curated_related_items(client, product_id, limit=limit)
    if curated:
        return RelatedProductsResponse(product_slug=slug, items=curated)

    # 2) Fallback: same-category shoppable products, cheapest first.
    category_id = product.get("category_id")
    if not category_id:
        return RelatedProductsResponse(product_slug=slug, items=[])

    siblings_response = (
        client.table("products")
        .select("id, name, slug, status")
        .eq("category_id", category_id)
        .eq("status", "active")
        .execute()
    )
    sibling_by_id = {
        str(row["id"]): row
        for row in (siblings_response.data or [])
        if row.get("id") and str(row["id"]) != product_id
    }
    item_map = _shoppable_related_items(client, sibling_by_id)
    items = sorted(
        item_map.values(),
        key=lambda item: (item.from_price_ngwee or 0, item.name),
    )
    return RelatedProductsResponse(product_slug=slug, items=items[:limit])


class PickupLocationResponse(BaseModel):
    id: str
    landmark: str
    lat: float
    lng: float


class PickupLocationsResponse(BaseModel):
    listing_id: str
    branch_tracked: bool
    locations: list[PickupLocationResponse] = Field(default_factory=list)


@router.get("/listings/{listing_id}/pickup-locations", response_model=PickupLocationsResponse)
def get_pickup_locations(
    listing_id: str,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> PickupLocationsResponse:
    """Active branches carrying a branch-tracked listing — the Customer PDP's
    required-pickup-branch selector reads this before Add to Cart.

    Same existence/visibility rule cart mutations already enforce (D36): an
    id the caller isn't eligible to see is answered as though it never
    existed, so this never leaks whether a wholesale listing exists.

    `branch_tracked=false` (legacy pooled listing) always returns an empty
    `locations` list — the PDP needs no selection for those. A genuinely
    branch-tracked listing with zero currently-active branches also returns
    an empty list with `branch_tracked=true`, so the caller can render an
    honest "no pickup branch available" state instead of a fabricated one.
    """
    fetch_listing(listing_id)

    if not is_branch_tracked(listing_id):
        return PickupLocationsResponse(listing_id=listing_id, branch_tracked=False, locations=[])

    rows = [row for row in fetch_branch_stock_rows(listing_id) if row.status == "active"]
    landmarks: dict[str, str] = {}
    if rows:
        response = (
            supabase.client.table("vendor_locations")
            .select("id, landmark")
            .in_("id", [row.location_id for row in rows])
            .execute()
        )
        for location_row in response.data or []:
            location_id = location_row.get("id")
            if location_id:
                landmarks[str(location_id)] = str(location_row.get("landmark") or "")

    return PickupLocationsResponse(
        listing_id=listing_id,
        branch_tracked=True,
        locations=[
            PickupLocationResponse(
                id=row.location_id,
                landmark=landmarks.get(row.location_id, ""),
                lat=row.lat,
                lng=row.lng,
            )
            for row in rows
        ],
    )


@router.get("/{slug}", response_model=ProductDetailResponse)
def get_product(
    slug: str,
    response: Response,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> ProductDetailResponse | RedirectResponse:
    cache_key = f"pdp:detail:{slug}"
    cached = get_local(cache_key)
    if isinstance(cached, ProductDetailResponse):
        response.headers["Cache-Control"] = PUBLIC_PRODUCT_CACHE_CONTROL
        return cached
    result = build_product_detail(supabase.client, slug)
    if isinstance(result, RedirectResponse):
        return result
    set_local(cache_key, result, ttl_seconds=PUBLIC_PRODUCT_LOCAL_TTL_SECONDS)
    # Anonymous, identical for every shopper (no per-user fields): safe to share briefly.
    response.headers["Cache-Control"] = PUBLIC_PRODUCT_CACHE_CONTROL
    return result


@router.get("/{slug}/related", response_model=RelatedProductsResponse)
def get_related_products(
    slug: str,
    response: Response,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> RelatedProductsResponse:
    cache_key = f"pdp:related:{slug}"
    cached = get_local(cache_key)
    if isinstance(cached, RelatedProductsResponse):
        response.headers["Cache-Control"] = PUBLIC_PRODUCT_CACHE_CONTROL
        return cached
    result = build_related_products(supabase.client, slug)
    set_local(cache_key, result, ttl_seconds=PUBLIC_PRODUCT_LOCAL_TTL_SECONDS)
    response.headers["Cache-Control"] = PUBLIC_PRODUCT_CACHE_CONTROL
    return result


def build_related_product_rails(
    client: Any, slug: str, *, listing_id: str | None = None
) -> RelatedProductRailsResponse:
    """Public retail suggestions, bound to an explicitly selected public seller.

    Curated relations are not relabelled as category matches. Vendor cards take
    precedence on overlap; every card links to the exact offer supplying its price.
    Availability is a browse snapshot, never a stock reservation.
    """
    product = _fetch_product_by_slug(client, slug)
    if product is None or product.get("status") != "active":
        raise AppError("product.not_found", "Product not found", 404)
    # Match the public PDP's wholesale/demo visibility, including its 404 policy.
    build_product_detail(client, slug)
    product_id = str(product["id"])
    result = RelatedProductRailsResponse(product_slug=slug)
    vendor_id: str | None = None
    if listing_id:
        source = (
            client.table("vendor_listings")
            .select(
                "id, product_id, vendor_id, wholesale, status, vendors!inner(status, display_name)"
            )
            .eq("id", listing_id)
            .eq("product_id", product_id)
            .eq("status", "active")
            .eq("vendors.status", "active")
            .execute()
        )
        source_rows = source.data or []
        row = source_rows[0] if source_rows else None
        if (
            row is not None
            and not row.get("wholesale")
            and (row.get("vendors") or {}).get("status") == "active"
            and row.get("vendor_id")
            and not fetch_demo_listing_ids(client, [listing_id])
        ):
            vendor_id = str(row["vendor_id"])
            result.listing_id = listing_id
            result.vendor_name = (row.get("vendors") or {}).get("display_name")

    if vendor_id:
        offered = (
            client.table("vendor_listings")
            .select("product_id")
            .eq("vendor_id", vendor_id)
            .eq("status", "active")
            .execute()
        )
        ids = list(
            {
                str(row["product_id"])
                for row in offered.data or []
                if row.get("product_id") and str(row["product_id"]) != product_id
            }
        )
        if ids:
            products = (
                client.table("products")
                .select("id, slug, name, status")
                .in_("id", ids)
                .eq("status", "active")
                .execute()
            )
            candidates = {
                str(row["id"]): row
                for row in products.data or []
                if row.get("status") == "active" and str(row["id"]) != product_id
            }
            matches = _shoppable_related_items(
                client, candidates, retail_available_only=True, vendor_id=vendor_id
            )
            result.same_vendor = sorted(
                matches.values(), key=lambda item: (item.from_price_ngwee or 0, item.slug)
            )[:RELATED_LIMIT]

    if product.get("category_id"):
        siblings = (
            client.table("products")
            .select("id, slug, name, status")
            .eq("category_id", product["category_id"])
            .eq("status", "active")
            .execute()
        )
        excluded_slugs = {item.slug for item in result.same_vendor} | {slug}
        candidates = {
            str(row["id"]): row
            for row in siblings.data or []
            if row.get("status") == "active"
            and str(row["id"]) != product_id
            and row.get("slug") not in excluded_slugs
        }
        matches = _shoppable_related_items(client, candidates, retail_available_only=True)
        result.same_category = sorted(
            matches.values(), key=lambda item: (item.from_price_ngwee or 0, item.slug)
        )[:RELATED_LIMIT]
    return result


@router.get("/{slug}/related-rails", response_model=RelatedProductRailsResponse)
def get_related_product_rails(
    slug: str,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
    listing_id: str | None = None,
) -> RelatedProductRailsResponse:
    return build_related_product_rails(supabase.client, slug, listing_id=listing_id)
