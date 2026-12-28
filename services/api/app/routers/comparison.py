from __future__ import annotations

import math
from typing import Annotated, Any, Literal, Protocol

from app.core.local_ttl import get_local, set_local
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.checkout import _load_delivery_zones, load_zone_fees, resolve_delivery_zone
from app.routers.checkout_payment import DEFAULT_COD_CAP_NGEWEE, _load_cod_cap_ngwee
from app.routers.products import _aggregate_vendor_ratings, _parse_vendor_row
from app.services.listings.demo import fetch_demo_listing_ids
from app.services.logistics.delivery_pricing import RawLine, price_checkout_delivery
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/products", tags=["comparison"])


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


EARTH_RADIUS_M = 6_371_000
LUSAKA_DELIVERY_RADIUS_M = 35_000

# Documented SQL (executed via PostgREST; bound params only).
# Hot path: active listings for a canonical product_id — uses partial index
# vendor_listings_product_id_active_idx (product_id) WHERE status = 'active'.
COMPARISON_LISTINGS_SQL = """
-- vendor_listings_product_id_active_idx: product_id partial index for active listings
SELECT
  vl.id,
  vl.price_ngwee,
  vl.condition,
  v.id AS vendor_id,
  v.slug AS vendor_slug,
  v.display_name,
  v.preferred_badge,
  vl_loc.landmark,
  vl_loc.lat,
  vl_loc.lng
FROM public.vendor_listings vl
JOIN public.vendors v
  ON v.id = vl.vendor_id
 AND v.status = 'active'
LEFT JOIN LATERAL (
  SELECT landmark, lat, lng
  FROM public.vendor_locations
  WHERE vendor_id = v.id
  ORDER BY created_at
  LIMIT 1
) vl_loc ON true
WHERE vl.product_id = $1::uuid
  AND vl.status = 'active'
ORDER BY vl.price_ngwee ASC, vl.id ASC;
"""


class _ServiceClient(Protocol):
    """Structural type for the service-role client provided by get_supabase_client."""

    @property
    def client(self) -> Any: ...


class ComparisonVendorResponse(BaseModel):
    id: str
    slug: str
    display_name: str
    preferred_badge: bool
    rating_avg: float | None = None
    rating_count: int = 0
    lat: float | None = None
    lng: float | None = None
    landmark: str | None = None


DeliveryFundingKind = Literal["customer", "vendor", "platform"]


class ComparisonListingItem(BaseModel):
    id: str
    price_ngwee: int
    condition: str
    vendor: ComparisonVendorResponse
    delivery_available: bool
    pickup_available: bool
    delivery_fee_ngwee: int | None = None
    delivery_funding: DeliveryFundingKind | None = None


class ComparisonResponse(BaseModel):
    product_id: str
    product_slug: str
    listing_count: int
    listings: list[ComparisonListingItem] = Field(default_factory=list)
    #: Cap for cash-on-delivery chips (from platform_config, default K500).
    cod_cap_ngwee: int = DEFAULT_COD_CAP_NGEWEE
    #: When false, hide pay-on-delivery chips (prepaid-only checkout).
    cod_chips_enabled: bool = True


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return EARTH_RADIUS_M * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def is_lusaka_delivery_available(lat: float | None, lng: float | None) -> bool:
    if lat is None or lng is None:
        return False
    # Lusaka CBD fallback reference for metro delivery eligibility (D16).
    return haversine_m(lat, lng, -15.4167, 28.2833) <= LUSAKA_DELIVERY_RADIUS_M


LUSAKA_BUYER_LAT = -15.4167
LUSAKA_BUYER_LNG = 28.2833


def _map_delivery_funding(raw: str) -> DeliveryFundingKind | None:
    if raw == "vendor_self":
        return "vendor"
    if raw == "customer":
        return "customer"
    if raw == "vendor":
        return "vendor"
    if raw == "platform":
        return "platform"
    return None


def _attach_comparison_delivery_fees(
    client: Any,
    listings: list[ComparisonListingItem],
) -> list[ComparisonListingItem]:
    """Quote delivery to default Lusaka CBD for each deliverable seller."""
    zones = _load_delivery_zones(_ServiceClientAdapter(client))
    zone_fees = load_zone_fees(zones)
    buyer_zone = resolve_delivery_zone(lat=LUSAKA_BUYER_LAT, lng=LUSAKA_BUYER_LNG)
    if buyer_zone is None or buyer_zone not in zone_fees:
        return listings

    enriched: list[ComparisonListingItem] = []
    for item in listings:
        if not item.delivery_available:
            enriched.append(item)
            continue
        prices = price_checkout_delivery(
            client,
            raw_lines=[
                RawLine(
                    vendor_id=item.vendor.id,
                    listing_id=item.id,
                    qty=1,
                    unit_price_ngwee=item.price_ngwee,
                    wholesale=False,
                )
            ],
            delivery_zones={item.vendor.id: buyer_zone},
            zone_fees=zone_fees,
        )
        priced = prices.get(item.vendor.id)
        if priced is None:
            enriched.append(item)
            continue
        enriched.append(
            item.model_copy(
                update={
                    "delivery_fee_ngwee": priced.customer_fee_ngwee,
                    "delivery_funding": _map_delivery_funding(priced.funding),
                }
            )
        )
    return enriched


class _ServiceClientAdapter:
    """Minimal adapter so checkout helpers accept a bare Supabase client."""

    def __init__(self, client: Any) -> None:
        self.client = client


def _fetch_product_by_slug(client: Any, slug: str) -> dict[str, Any] | None:
    return _single_row(
        client.table("products")
        .select("id, slug, status, merged_into_id")
        .eq("slug", slug)
        .maybe_single()
        .execute()
    )


_PICKUP_OPTIONS = frozenset({"pickup_shop", "pickup_nationwide"})


def _pickup_available(raw_options: object, *, has_pin: bool) -> bool:
    """Agree with checkout: a pin is not pickup when the listing opts out of collection."""
    if isinstance(raw_options, list) and raw_options:
        offered = {str(option) for option in raw_options}
        return has_pin and bool(offered & _PICKUP_OPTIONS)
    return has_pin


def build_comparison(
    client: Any,
    slug: str,
) -> ComparisonResponse:
    product = _fetch_product_by_slug(client, slug)
    if product is None:
        raise AppError("product.not_found", "Product not found", 404)

    status = str(product.get("status") or "")
    if status != "active":
        raise AppError("product.not_found", "Product not found", 404)

    product_id = str(product["id"])

    listings_response = (
        client.table("vendor_listings")
        .select(
            "id, price_ngwee, condition, wholesale, fulfilment_options, "
            "vendors!inner("
            "id, slug, display_name, preferred_badge, status, "
            "vendor_locations(landmark, lat, lng)"
            ")"
        )
        .eq("product_id", product_id)
        .eq("status", "active")
        .eq("vendors.status", "active")
        .order("price_ngwee")
        .order("id")
        .execute()
    )
    listing_rows = listings_response.data or []
    # Wholesale prices live only in the vendor app: wholesale listings are
    # excluded from the customer price comparison.
    retail_rows = [row for row in listing_rows if not row.get("wholesale")]
    # D36: an emptied comparison must be indistinguishable from a product that
    # does not exist — an empty-but-200 comparison confirms the product is real.
    if listing_rows and not retail_rows:
        raise AppError("product.not_found", "Product not found", 404)
    listing_rows = retail_rows

    listing_ids = [str(row["id"]) for row in listing_rows if row.get("id")]
    demo_listing_ids = fetch_demo_listing_ids(client, listing_ids)
    if demo_listing_ids:
        remaining = [
            row for row in listing_rows if str(row.get("id") or "") not in demo_listing_ids
        ]
        # Demo-only products are hidden on public comparison (same as PDP).
        if listing_rows and not remaining:
            raise AppError("product.not_found", "Product not found", 404)
        listing_rows = remaining

    vendor_ids: list[str] = []
    for row in listing_rows:
        vendor = row.get("vendors")
        if isinstance(vendor, dict) and vendor.get("id"):
            vendor_ids.append(str(vendor["id"]))
    vendor_ratings = _aggregate_vendor_ratings(client, list(dict.fromkeys(vendor_ids)))

    listings: list[ComparisonListingItem] = []
    for row in listing_rows:
        vendor_raw = row.get("vendors")
        if not isinstance(vendor_raw, dict):
            continue

        vendor_id = str(vendor_raw["id"])
        rating_avg, rating_count = vendor_ratings.get(vendor_id, (None, 0))
        vendor_summary = _parse_vendor_row(
            vendor_raw,
            rating_avg=rating_avg,
            rating_count=rating_count,
        )

        lat = vendor_summary.location.lat if vendor_summary.location else None
        lng = vendor_summary.location.lng if vendor_summary.location else None
        landmark = vendor_summary.location.landmark if vendor_summary.location else None
        pickup_available = _pickup_available(
            row.get("fulfilment_options"),
            has_pin=lat is not None and lng is not None,
        )

        listings.append(
            ComparisonListingItem(
                id=str(row["id"]),
                price_ngwee=int(row["price_ngwee"]),
                condition=str(row.get("condition") or "new"),
                vendor=ComparisonVendorResponse(
                    id=vendor_summary.id,
                    slug=vendor_summary.slug,
                    display_name=vendor_summary.display_name,
                    preferred_badge=vendor_summary.preferred_badge,
                    rating_avg=vendor_summary.rating_avg,
                    rating_count=vendor_summary.rating_count,
                    lat=lat,
                    lng=lng,
                    landmark=landmark or None,
                ),
                delivery_available=is_lusaka_delivery_available(lat, lng),
                pickup_available=pickup_available,
            )
        )

    listings = _attach_comparison_delivery_fees(client, listings)
    cod_cap = _load_cod_cap_ngwee(_ServiceClientAdapter(client))

    return ComparisonResponse(
        product_id=product_id,
        product_slug=str(product["slug"]),
        listing_count=len(listings),
        listings=listings,
        cod_cap_ngwee=cod_cap,
        cod_chips_enabled=True,
    )


@router.get("/{slug}/comparison", response_model=ComparisonResponse)
def get_product_comparison(
    slug: str,
    response: Response,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> ComparisonResponse:
    cache_key = f"pdp:comparison:{slug}"
    cached = get_local(cache_key)
    if isinstance(cached, ComparisonResponse):
        response.headers["Cache-Control"] = "public, s-maxage=30, stale-while-revalidate=60"
        return cached
    result = build_comparison(supabase.client, slug)
    set_local(cache_key, result, ttl_seconds=30.0)
    response.headers["Cache-Control"] = "public, s-maxage=30, stale-while-revalidate=60"
    return result
