from __future__ import annotations

import logging
import math
import re
from datetime import datetime
from typing import Annotated, Any, Literal, Protocol, cast
from uuid import UUID

from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.core.ratelimit_policies import PUBLIC_DIRECTORY_READ
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.comparison import is_lusaka_delivery_available
from app.schemas.offers import OfferBadgeOut
from app.services.branches.rules import multi_branch_enabled
from app.services.brand_theme import read_brand_theme
from app.services.db_chunk import chunked_in_query
from app.services.listings.availability import is_listing_available
from app.services.listings.demo import (
    fetch_demo_event_ids,
    fetch_demo_listing_ids,
    fetch_demo_only_vendor_ids,
    fetch_demo_service_ids,
)
from app.services.moderation.private_text import (
    public_service_row,
    public_shop_name,
    public_shop_row,
)
from app.services.offers.badges import vendor_listing_badges
from app.services.rfq.public_numbers import shops_with_private_numbers, without_private_numbers
from app.services.vendors.hours import (
    LUSAKA_TZ,
    is_open_at,
    next_open_at,
    weekly_schedule,
)
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/directory", tags=["directory"])
logger = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 24
MAX_PAGE_SIZE = 48
EARTH_RADIUS_M = 6_371_000

DirectoryBadge = Literal["preferred", "verified"]
CommercialTier = Literal["bronze", "silver", "gold", "platinum"]


class _ServiceClient(Protocol):
    @property
    def client(self) -> Any: ...


class FacetBucket(BaseModel):
    value: str
    count: int


class DirectoryFacets(BaseModel):
    categories: list[FacetBucket] = Field(default_factory=list)
    locations: list[FacetBucket] = Field(default_factory=list)
    badges: list[FacetBucket] = Field(default_factory=list)


def _parse_commercial_tier(value: Any) -> CommercialTier | None:
    if not isinstance(value, str):
        return None
    token = value.strip().lower()
    if token in ("bronze", "silver", "gold", "platinum"):
        return cast(CommercialTier, token)
    return None


class DirectoryVendorItem(BaseModel):
    id: str
    slug: str
    display_name: str
    description: str | None = None
    logo_url: str | None = None
    cover_url: str | None = None
    preferred_badge: bool = False
    kyc_tier: int | None = None
    commercial_tier: CommercialTier | None = None
    verified: bool = False
    landmark: str | None = None
    lat: float | None = None
    lng: float | None = None
    categories: list[str] = Field(default_factory=list)
    rating_avg: float | None = None
    rating_count: int = 0
    listing_count: int = 0


class DirectoryListResponse(BaseModel):
    items: list[DirectoryVendorItem]
    facets: DirectoryFacets
    total: int
    page: int
    page_size: int


class DaySchedule(BaseModel):
    day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    opens: str
    closes: str


class VendorLocationDetail(BaseModel):
    landmark: str
    lat: float
    lng: float
    hours: dict[str, Any] = Field(default_factory=dict)
    # R02-P10. Additive: computed server-side so the client never has to derive
    # "open" from its own clock. `None` means the branch publishes no usable
    # hours — distinct from `False`, which means it is genuinely shut now.
    open_now: bool | None = None
    next_open_at: datetime | None = None
    #: Business Home: normalised open days (Mon→Sun) whatever shape `hours` is
    #: stored in, so the storefront never renders raw JSON.
    schedule: list[DaySchedule] = Field(default_factory=list)


class DirectoryListingItem(BaseModel):
    id: str
    title: str
    product_slug: str | None = None
    price_ngwee: int
    condition: str
    product_class: str = "A"
    sale_unit: str = "each"
    unit_step_milli: int = Field(default=1000, ge=1)
    min_steps: int = Field(default=1, ge=1)
    fulfilment_mode: str = "stocked"
    lead_time_days: int | None = None
    in_stock: bool
    image_public_id: str | None = None
    #: Storefront category chips; None for standalone (non-canonical) listings.
    category_slug: str | None = None
    category_name: str | None = None
    #: Business Home (customer-first): same rule as the comparison/PLP paths —
    #: Lusaka-metro delivery from the shop's first branch, pickup when the shop
    #: has a mappable branch.
    delivery_available: bool = False
    pickup_available: bool = False
    #: Other active shops selling the same canonical product ("Compare with
    #: other shops"). Zero for standalone listings.
    other_offers_count: int = 0
    other_min_price_ngwee: int | None = None
    #: W8 live offer this listing takes part in (flag `bundles`).
    offer_badge: OfferBadgeOut | None = None


class ReviewsSummary(BaseModel):
    rating_avg: float | None = None
    rating_count: int = 0


class VendorProfileDetail(BaseModel):
    id: str
    slug: str
    display_name: str
    description: str | None = None
    logo_url: str | None = None
    cover_url: str | None = None
    whatsapp_msisdn: str | None = None
    preferred_badge: bool = False
    kyc_tier: int | None = None
    commercial_tier: CommercialTier | None = None
    verified: bool = False
    order_count: int = 0
    location: VendorLocationDetail | None = None
    locations: list[VendorLocationDetail] = Field(default_factory=list)
    #: Storefront-only colours {primary, accent}, AA-clamped; None = platform palette.
    brand_theme: dict[str, str | None] | None = None
    created_at: str | None = None


class VendorServiceItem(BaseModel):
    id: str
    title: str
    category: str | None = None
    from_price_ngwee: int | None = None
    image_public_id: str | None = None
    service_area: str | None = None
    #: Fixed-price "book now" services (0055); otherwise quote-based.
    bookable: bool = False
    booking_price_ngwee: int | None = None


class VendorEventItem(BaseModel):
    id: str
    slug: str
    title: str
    image_public_id: str | None = None
    #: Business Home: next upcoming date. Only events with one are "live".
    next_starts_at: datetime | None = None


class ClipAuthor(BaseModel):
    """Who posted the clip.

    Seam for customer creator clips (later, not built): today every clip is a
    ``business`` clip from ``video_clips.vendor_id``. A future ``creator`` clip
    (a customer acting as an influencer, tagging this shop) carries its own
    profile slug, so the row can link to the creator's page without changing
    this shape.
    """

    kind: Literal["business", "creator"] = "business"
    slug: str
    display_name: str


class VendorClipItem(BaseModel):
    id: str
    poster_url: str | None = None
    caption: str | None = None
    duration_s: int | None = None
    author: ClipAuthor | None = None


class BranchLink(BaseModel):
    """A sibling shop card ("Other branches" on /v/[slug])."""

    slug: str
    display_name: str
    landmark: str | None = None
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    hours: dict[str, Any] = Field(default_factory=dict)
    #: None = the branch publishes no usable hours (not "closed").
    open_now: bool | None = None
    #: Plain phone digits shown as text (contact phone, else WhatsApp number).
    phone: str | None = None
    #: Vendor-supplied https map link, else a map search on the branch GPS.
    map_url: str | None = None


class BusinessSummary(BaseModel):
    """Parent business of a multi-branch storefront (flag ``multi_branch``)."""

    name: str
    other_branches: list[BranchLink] = Field(default_factory=list)


class VendorProfileResponse(BaseModel):
    vendor: VendorProfileDetail
    #: Only when ``multi_branch`` is on and the business has other approved shops.
    business: BusinessSummary | None = None
    listings: list[DirectoryListingItem] = Field(default_factory=list)
    services: list[VendorServiceItem] = Field(default_factory=list)
    events: list[VendorEventItem] = Field(default_factory=list)
    reviews_summary: ReviewsSummary
    #: Business Home clips row — always empty while the `clips` flag is off.
    clips: list[VendorClipItem] = Field(default_factory=list)
    #: Business Home offers block. No coupons table exists yet, so `offers`
    #: stays [] and the section never shows; `offers_enabled` is the raw flag.
    offers: list[VendorOfferItem] = Field(default_factory=list)
    offers_enabled: bool = False
    #: Which Business Home sections may render: flag ON *and* at least one live
    #: item. The page never shows an empty section.
    sections: BusinessSections = Field(default_factory=lambda: BusinessSections())


class VendorOfferItem(BaseModel):
    """Seam for shop-funded offers/coupons (no table yet)."""

    id: str
    title: str
    ends_at: datetime | None = None


class BusinessSections(BaseModel):
    products: bool = False
    services: bool = False
    events: bool = False
    offers: bool = False
    clips: bool = False


#: Business Home section -> (`feature_flags` row, value when the row is missing).
#: Products, services and events are live selling surfaces, so their rows are
#: kill switches (missing = ON). Clips and offers are unreleased (missing = OFF).
SECTION_FLAGS: dict[str, tuple[str, bool]] = {
    "products": ("business_home_products", True),
    "services": ("business_home_services", True),
    "events": ("business_home_events", True),
    "clips": ("clips", False),
    "offers": ("business_offers", False),
}


VendorProfileResponse.model_rebuild()


def _section_flags(client: Any) -> dict[str, bool]:
    """All Business Home section flags in one read."""
    defaults = {section: default for section, (_, default) in SECTION_FLAGS.items()}
    try:
        response = (
            client.table("feature_flags")
            .select("flag, enabled")
            .in_("flag", [flag for flag, _ in SECTION_FLAGS.values()])
            .execute()
        )
    except Exception:
        return defaults
    by_flag = {
        str(row["flag"]): bool(row.get("enabled"))
        for row in (getattr(response, "data", None) or [])
        if isinstance(row, dict) and row.get("flag")
    }
    return {
        section: by_flag.get(flag, default) for section, (flag, default) in SECTION_FLAGS.items()
    }


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    return EARTH_RADIUS_M * math.acos(
        min(
            1.0,
            max(
                -1.0,
                math.cos(math.radians(lat1))
                * math.cos(math.radians(lat2))
                * math.cos(math.radians(lng2) - math.radians(lng1))
                + math.sin(math.radians(lat1)) * math.sin(math.radians(lat2)),
            ),
        )
    )


def _is_verified(effective_tier: int | None, preferred_badge: bool) -> bool:
    """Verified only via preferred badge or auditable approved T2+ KYC (not bare tier)."""
    return bool(preferred_badge or (effective_tier is not None and effective_tier >= 2))


# Terminal successful order states — the public "orders fulfilled" trust signal.
COMPLETED_ORDER_STATES = ("delivered", "completed")


def _count_completed_orders(client: Any, vendor_id: str) -> int:
    """Number of the vendor's successfully-fulfilled orders (delivered or completed)."""
    response = (
        client.table("orders")
        .select("id", count="exact")
        .eq("vendor_id", vendor_id)
        .in_("status", list(COMPLETED_ORDER_STATES))
        .execute()
    )
    count = getattr(response, "count", None)
    if isinstance(count, int):
        return count
    data = getattr(response, "data", None)
    return len(data) if isinstance(data, list) else 0


def _sanitize_query(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[%_\\]", "", value.strip())
    return cleaned or None


def _parse_badges(raw: str | None) -> list[DirectoryBadge]:
    if not raw:
        return []
    allowed: set[str] = {"preferred", "verified"}
    badges: list[DirectoryBadge] = []
    for part in raw.split(","):
        token = part.strip().lower()
        if token in allowed and token not in badges:
            badges.append(cast(DirectoryBadge, token))
    return badges


def _first_location(row: dict[str, Any]) -> dict[str, Any] | None:
    locations = row.get("vendor_locations")
    if isinstance(locations, list) and locations:
        first = locations[0]
        if isinstance(first, dict):
            return first
    return None


def _parse_locations(row: dict[str, Any]) -> list[VendorLocationDetail]:
    """All of a vendor's branches (a vendor may have many vendor_locations rows)."""
    raw = row.get("vendor_locations")
    if not isinstance(raw, list):
        return []
    parsed: list[VendorLocationDetail] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        hours = item.get("hours")
        now = datetime.now(LUSAKA_TZ)
        has_hours = isinstance(hours, dict) and bool(hours)
        parsed.append(
            VendorLocationDetail(
                landmark=str(item.get("landmark") or ""),
                lat=float(item.get("lat") or 0),
                lng=float(item.get("lng") or 0),
                hours=hours if isinstance(hours, dict) else {},
                # A branch with no published hours reports None, not False: we
                # do not know that it is shut, and saying so would be a claim
                # the data cannot support.
                open_now=is_open_at(hours, now) if has_hours else None,
                next_open_at=next_open_at(hours, now) if has_hours else None,
                schedule=[
                    DaySchedule(day=cast(Any, day), opens=opens, closes=closes)
                    for day, opens, closes in weekly_schedule(hours)
                ],
            )
        )
    return parsed


def _any_branch_open_now(row: dict[str, Any], *, now: datetime | None = None) -> bool:
    """True when at least one of the vendor's branches is open right now.

    Any branch counts: a vendor with a shut head office and an open market
    stall is, to a customer looking for somewhere to buy, open.
    """
    raw = row.get("vendor_locations")
    if not isinstance(raw, list):
        return False
    at = now or datetime.now(LUSAKA_TZ)
    return any(isinstance(item, dict) and is_open_at(item.get("hours"), at) for item in raw)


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


def _vendor_category_paths(client: Any, vendor_ids: list[str]) -> dict[str, set[str]]:
    if not vendor_ids:
        return {}

    listings_response = (
        client.table("vendor_listings")
        .select("id, vendor_id, products(category_id, categories(path))")
        .in_("vendor_id", vendor_ids)
        .eq("status", "active")
        .execute()
    )
    listing_rows = listings_response.data or []
    demo_listing_ids = fetch_demo_listing_ids(
        client, [str(row["id"]) for row in listing_rows if row.get("id")]
    )

    category_paths: dict[str, set[str]] = {vendor_id: set() for vendor_id in vendor_ids}
    for row in listing_rows:
        listing_id = str(row.get("id") or "")
        if listing_id in demo_listing_ids:
            continue
        vendor_id = str(row.get("vendor_id") or "")
        if vendor_id not in category_paths:
            continue
        product = row.get("products")
        if not isinstance(product, dict):
            continue
        categories = product.get("categories")
        if isinstance(categories, dict):
            path = categories.get("path")
            if isinstance(path, str) and path:
                category_paths[vendor_id].add(path)
    return category_paths


def _vendor_listing_counts(client: Any, vendor_ids: list[str]) -> dict[str, int]:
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
    demo_listing_ids = fetch_demo_listing_ids(
        client, [str(row["id"]) for row in listing_rows if row.get("id")]
    )
    counts: dict[str, int] = {vendor_id: 0 for vendor_id in vendor_ids}
    for row in listing_rows:
        listing_id = str(row.get("id") or "")
        if listing_id in demo_listing_ids:
            continue
        vendor_id = str(row.get("vendor_id") or "")
        if vendor_id in counts:
            counts[vendor_id] += 1
    return counts


def _matches_category(category_paths: set[str], category_filter: str) -> bool:
    prefix = category_filter.strip().strip("/")
    if not prefix:
        return True
    return any(path == prefix or path.startswith(f"{prefix}/") for path in category_paths)


def _matches_query(row: dict[str, Any], query: str) -> bool:
    needle = query.casefold()
    display_name = str(row.get("display_name") or "").casefold()
    description = str(row.get("description") or "").casefold()
    return needle in display_name or needle in description


def _matches_location(
    location_row: dict[str, Any] | None,
    *,
    location: str | None,
    lat: float | None,
    lng: float | None,
    radius_km: float | None,
) -> bool:
    if location_row is None:
        return location is None and lat is None and lng is None

    landmark = str(location_row.get("landmark") or "")
    if location:
        if location.casefold() not in landmark.casefold():
            return False

    if lat is not None and lng is not None and radius_km is not None:
        row_lat = location_row.get("lat")
        row_lng = location_row.get("lng")
        if row_lat is None or row_lng is None:
            return False
        distance_m = haversine_m(lat, lng, float(row_lat), float(row_lng))
        if distance_m > radius_km * 1000:
            return False

    return True


def _matches_badges(
    row: dict[str, Any],
    badges: list[DirectoryBadge],
    *,
    approved_tiers: dict[str, int],
) -> bool:
    if not badges:
        return True
    preferred = bool(row.get("preferred_badge"))
    effective_tier = approved_tiers.get(str(row.get("id") or ""))
    verified = _is_verified(effective_tier, preferred)
    for badge in badges:
        if badge == "preferred" and not preferred:
            return False
        if badge == "verified" and not verified:
            return False
    return True


def _build_directory_item(
    row: dict[str, Any],
    *,
    location_row: dict[str, Any] | None,
    category_paths: set[str],
    rating_avg: float | None,
    rating_count: int,
    listing_count: int,
    approved_tiers: dict[str, int],
) -> DirectoryVendorItem:
    preferred_badge = bool(row.get("preferred_badge"))
    vendor_id = str(row["id"])
    # Surface only auditable approved tier publicly; orphaned bare tiers stay hidden.
    effective_tier = approved_tiers.get(vendor_id)
    top_categories = sorted({path.split("/")[0] for path in category_paths if path})

    return DirectoryVendorItem(
        id=vendor_id,
        slug=str(row["slug"]),
        display_name=str(row["display_name"]),
        description=row.get("description"),
        logo_url=row.get("logo_url"),
        cover_url=row.get("cover_url"),
        preferred_badge=preferred_badge,
        kyc_tier=effective_tier,
        commercial_tier=_parse_commercial_tier(row.get("commercial_tier")),
        verified=_is_verified(effective_tier, preferred_badge),
        landmark=str(location_row.get("landmark")) if location_row else None,
        lat=(
            float(location_row["lat"])
            if location_row and location_row.get("lat") is not None
            else None
        ),
        lng=(
            float(location_row["lng"])
            if location_row and location_row.get("lng") is not None
            else None
        ),
        categories=top_categories,
        rating_avg=rating_avg,
        rating_count=rating_count,
        listing_count=listing_count,
    )


def _compute_facets(items: list[DirectoryVendorItem]) -> DirectoryFacets:
    category_counts: dict[str, int] = {}
    location_counts: dict[str, int] = {}
    badge_counts = {"preferred": 0, "verified": 0}

    for item in items:
        for category in item.categories:
            category_counts[category] = category_counts.get(category, 0) + 1
        if item.landmark:
            location_counts[item.landmark] = location_counts.get(item.landmark, 0) + 1
        if item.preferred_badge:
            badge_counts["preferred"] += 1
        if item.verified:
            badge_counts["verified"] += 1

    return DirectoryFacets(
        categories=[
            FacetBucket(value=value, count=count)
            for value, count in sorted(category_counts.items())
        ],
        locations=[
            FacetBucket(value=value, count=count)
            for value, count in sorted(location_counts.items())
        ],
        badges=[
            FacetBucket(value=value, count=count)
            for value, count in badge_counts.items()
            if count > 0
        ],
    )


def list_directory_vendors(
    client: Any,
    *,
    q: str | None = None,
    category: str | None = None,
    location: str | None = None,
    badges: list[DirectoryBadge] | None = None,
    lat: float | None = None,
    lng: float | None = None,
    radius_km: float | None = None,
    open_now: bool = False,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> DirectoryListResponse:
    vendors_response = (
        client.table("vendors")
        .select(
            "id, slug, display_name, description, logo_url, cover_url, status, kyc_tier, "
            "commercial_tier, preferred_badge, vendor_locations(landmark, lat, lng, hours)"
        )
        .eq("status", "active")
        .order("display_name")
        .execute()
    )
    vendor_rows = vendors_response.data or []
    vendor_ids = [str(row["id"]) for row in vendor_rows if row.get("id")]
    vendor_rows = without_private_numbers(client, vendor_rows)
    # D25 / VC-P06: vendors whose catalogue is entirely demo seed inventory are
    # excluded from the public directory (demo lives on demo routes only).
    demo_only_vendor_ids = fetch_demo_only_vendor_ids(client, vendor_ids)
    if demo_only_vendor_ids:
        vendor_rows = [
            row for row in vendor_rows if str(row.get("id") or "") not in demo_only_vendor_ids
        ]
        vendor_ids = [str(row["id"]) for row in vendor_rows if row.get("id")]

    from app.services.kyc.eligibility import load_approved_tiers_for_client

    approved_tiers = load_approved_tiers_for_client(client, vendor_ids)
    ratings = _aggregate_vendor_ratings(client, vendor_ids)
    category_map = _vendor_category_paths(client, vendor_ids)
    listing_counts = _vendor_listing_counts(client, vendor_ids)

    filtered_items: list[DirectoryVendorItem] = []
    for row in vendor_rows:
        vendor_id = str(row.get("id") or "")
        location_row = _first_location(row)
        category_paths = category_map.get(vendor_id, set())

        if q and not _matches_query(row, q):
            continue
        if category and not _matches_category(category_paths, category):
            continue
        if not _matches_location(
            location_row,
            location=location,
            lat=lat,
            lng=lng,
            radius_km=radius_km,
        ):
            continue
        if not _matches_badges(row, badges or [], approved_tiers=approved_tiers):
            continue
        # R02-P10: opt-in only. A vendor with no usable hours is EXCLUDED from
        # an open_now=true result set rather than assumed open — the filter
        # answers "shops I can walk into now", and an unknown is not a yes.
        if open_now and not _any_branch_open_now(row):
            continue

        rating_avg, rating_count = ratings.get(vendor_id, (None, 0))
        filtered_items.append(
            _build_directory_item(
                row,
                location_row=location_row,
                category_paths=category_paths,
                rating_avg=rating_avg,
                rating_count=rating_count,
                listing_count=listing_counts.get(vendor_id, 0),
                approved_tiers=approved_tiers,
            )
        )

    total = len(filtered_items)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = filtered_items[start:end]

    all_items = [
        _build_directory_item(
            row,
            location_row=_first_location(row),
            category_paths=category_map.get(str(row.get("id") or ""), set()),
            rating_avg=ratings.get(str(row.get("id") or ""), (None, 0))[0],
            rating_count=ratings.get(str(row.get("id") or ""), (None, 0))[1],
            listing_count=listing_counts.get(str(row.get("id") or ""), 0),
            approved_tiers=approved_tiers,
        )
        for row in vendor_rows
    ]

    return DirectoryListResponse(
        items=page_items,
        facets=_compute_facets(all_items),
        total=total,
        page=page,
        page_size=page_size,
    )


def _listing_title(row: dict[str, Any], product_name: str) -> str:
    override = row.get("title_override")
    if isinstance(override, str) and override.strip():
        return override.strip()
    return product_name


def _resolve_previous_slug(client: Any, slug: str) -> str | None:
    """A vendor may change its slug once (M12-P09), which records the old slug in
    ``caps_snapshot.previous_slug``. Map an old slug to the vendor's current slug so
    a stale link 301s instead of 404ing."""
    response = (
        client.table("vendors")
        .select("slug, status, caps_snapshot")
        .eq("caps_snapshot->>previous_slug", slug)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    data = getattr(response, "data", None)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        current = data[0].get("slug")
        if isinstance(current, str) and current and current != slug:
            return current
    return None


def _fetch_vendor_services(client: Any, vendor_id: str) -> list[VendorServiceItem]:
    response = (
        client.table("services")
        .select(
            "id, title, category, from_price_ngwee, portfolio_images, status, "
            "service_area, bookable, booking_price_ngwee"
        )
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .execute()
    )
    items: list[VendorServiceItem] = []
    for row in response.data or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        row = public_service_row(row)
        images = row.get("portfolio_images")
        image = images[0] if isinstance(images, list) and images else None
        price = row.get("from_price_ngwee")
        items.append(
            VendorServiceItem(
                id=str(row["id"]),
                title=str(row.get("title") or ""),
                category=(str(row.get("category")) if row.get("category") else None),
                from_price_ngwee=(int(price) if price is not None else None),
                image_public_id=(str(image) if isinstance(image, str) and image else None),
                service_area=(str(row["service_area"]) if row.get("service_area") else None),
                bookable=bool(row.get("bookable")),
                booking_price_ngwee=(
                    int(row["booking_price_ngwee"])
                    if row.get("bookable") and row.get("booking_price_ngwee") is not None
                    else None
                ),
            )
        )
    return items


CLIPS_ROW_LIMIT = 6


def _fetch_vendor_clips(
    client: Any, vendor_id: str, author: ClipAuthor | None = None
) -> list[VendorClipItem]:
    """Published clips for the Business Home row (caller gates on `clips`)."""
    try:
        response = (
            client.table("video_clips")
            .select("id, poster_url, caption, duration_s, status")
            .eq("vendor_id", vendor_id)
            .eq("status", "published")
            .order("published_at", desc=True)
            .limit(CLIPS_ROW_LIMIT)
            .execute()
        )
    except Exception:
        return []
    clips: list[VendorClipItem] = []
    for row in response.data or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        duration = row.get("duration_s")
        clips.append(
            VendorClipItem(
                id=str(row["id"]),
                poster_url=(str(row["poster_url"]) if row.get("poster_url") else None),
                caption=(str(row["caption"]) if row.get("caption") else None),
                duration_s=int(duration) if isinstance(duration, int) else None,
                author=author,
            )
        )
    return clips


def _other_offers_by_product(
    client: Any,
    vendor_id: str,
    product_ids: list[str],
) -> dict[str, tuple[int, int]]:
    """{product_id: (other_shop_count, lowest_other_price_ngwee)}.

    "Never trap the customer on one shop": counts other *active* shops' active
    retail listings of the same canonical product. Wholesale prices are
    vendor-app only (founder decision), so wholesale rows never count, for
    anyone; demo listings are excluded as in the comparison endpoint.
    """
    if not product_ids:
        return {}
    response = (
        client.table("vendor_listings")
        .select("id, product_id, vendor_id, price_ngwee, wholesale, vendors!inner(status)")
        .in_("product_id", product_ids)
        .eq("status", "active")
        .execute()
    )
    rows = [
        row
        for row in (response.data or [])
        if isinstance(row, dict)
        and str(row.get("vendor_id") or "") != vendor_id
        and not row.get("wholesale")
        and isinstance(row.get("vendors"), dict)
        and row["vendors"].get("status") == "active"
    ]
    demo_ids = fetch_demo_listing_ids(client, [str(row["id"]) for row in rows if row.get("id")])
    shops: dict[str, set[str]] = {}
    lowest: dict[str, int] = {}
    for row in rows:
        if str(row.get("id") or "") in demo_ids:
            continue
        product_id = str(row.get("product_id") or "")
        price = row.get("price_ngwee")
        if not product_id or not isinstance(price, int):
            continue
        shops.setdefault(product_id, set()).add(str(row.get("vendor_id")))
        lowest[product_id] = min(price, lowest.get(product_id, price))
    return {pid: (len(vendors), lowest[pid]) for pid, vendors in shops.items()}


def _fetch_vendor_events(client: Any, vendor_id: str) -> list[VendorEventItem]:
    response = (
        client.table("events")
        .select("id, slug, title, images, status")
        .eq("organiser_vendor_id", vendor_id)
        .eq("status", "published")
        .execute()
    )
    items: list[VendorEventItem] = []
    for row in response.data or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        images = row.get("images")
        image = images[0] if isinstance(images, list) and images else None
        items.append(
            VendorEventItem(
                id=str(row["id"]),
                slug=str(row.get("slug") or ""),
                title=str(row.get("title") or ""),
                image_public_id=(str(image) if isinstance(image, str) and image else None),
            )
        )
    return _keep_live_events(client, items)


def _keep_live_events(
    client: Any, items: list[VendorEventItem], *, now: datetime | None = None
) -> list[VendorEventItem]:
    """Business Home shows an event only while it has an upcoming date.

    A published event whose dates have all passed is not something a customer
    can attend, so it must not keep the Events section open.
    """
    if not items:
        return []
    at = now or datetime.now(LUSAKA_TZ)
    response = (
        client.table("event_instances")
        .select("event_id, starts_at")
        .in_("event_id", [item.id for item in items])
        .execute()
    )
    next_start: dict[str, datetime] = {}
    for row in response.data or []:
        if not isinstance(row, dict):
            continue
        raw = row.get("starts_at")
        try:
            starts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if starts.tzinfo is None or starts < at:
            continue
        event_id = str(row.get("event_id") or "")
        if event_id not in next_start or starts < next_start[event_id]:
            next_start[event_id] = starts
    live = [
        item.model_copy(update={"next_starts_at": next_start[item.id]})
        for item in items
        if item.id in next_start
    ]
    return sorted(live, key=lambda item: item.next_starts_at or at)


def get_vendor_profile(
    client: Any,
    slug: str,
) -> VendorProfileResponse | RedirectResponse:
    vendor_response = (
        client.table("vendors")
        .select(
            "id, slug, display_name, description, logo_url, cover_url, whatsapp_msisdn, status, "
            "kyc_tier, commercial_tier, preferred_badge, created_at, brand_theme, business_id, "
            "vendor_locations(landmark, lat, lng, hours)"
        )
        .eq("slug", slug)
        .maybe_single()
        .execute()
    )
    row = vendor_response.data
    if not isinstance(row, dict):
        redirect_slug = _resolve_previous_slug(client, slug)
        if redirect_slug:
            return RedirectResponse(url=f"/directory/{redirect_slug}", status_code=301)
        raise AppError("vendor.not_found", "Vendor not found", 404)

    status = str(row.get("status") or "")
    if status != "active":
        raise AppError("vendor.not_found", "Vendor not found", 404)

    vendor_id = str(row["id"])
    number_is_private = vendor_id in shops_with_private_numbers(client, [vendor_id])
    if number_is_private:
        row = {**public_shop_row(row), "whatsapp_msisdn": None}
    preferred_badge = bool(row.get("preferred_badge"))
    from app.services.kyc.eligibility import load_approved_tiers_for_client

    approved_tiers = load_approved_tiers_for_client(client, [vendor_id])
    effective_tier = approved_tiers.get(vendor_id)

    # `location` (singular) stays for backward compatibility; `locations` is the
    # full branch list.
    locations = _parse_locations(row)
    location = locations[0] if locations else None

    listings_response = (
        client.table("vendor_listings")
        .select(
            "id, product_id, title_override, price_ngwee, condition, product_class, "
            "sale_unit, unit_step_milli, min_steps, fulfilment_mode, lead_time_days, "
            "vendor_capacity_per_week, stock_mode, stock_qty, moq, "
            "status, wholesale, "
            "products(name, slug, status, categories(slug, name))"
        )
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .order("price_ngwee")
        .execute()
    )
    listing_rows = listings_response.data or []
    # Wholesale prices live only in the vendor app: wholesale listings are
    # never part of the customer-facing storefront.
    listing_rows = [row for row in listing_rows if not row.get("wholesale")]
    listing_ids = [str(item["id"]) for item in listing_rows if item.get("id")]
    demo_listing_ids = fetch_demo_listing_ids(client, listing_ids)
    if demo_listing_ids:
        listing_rows = [
            row for row in listing_rows if str(row.get("id") or "") not in demo_listing_ids
        ]
        listing_ids = [str(item["id"]) for item in listing_rows if item.get("id")]

    images_by_listing: dict[str, str | None] = {listing_id: None for listing_id in listing_ids}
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
            if listing_id in images_by_listing and images_by_listing[listing_id] is None:
                public_id = image_row.get("cloudinary_public_id")
                if isinstance(public_id, str) and public_id:
                    images_by_listing[listing_id] = public_id

    first_branch = locations[0] if locations else None
    delivery_available = bool(
        first_branch and is_lusaka_delivery_available(first_branch.lat, first_branch.lng)
    )
    pickup_available = first_branch is not None
    other_offers = _other_offers_by_product(
        client,
        vendor_id,
        sorted(
            {str(item["product_id"]) for item in listing_rows if item.get("product_id") is not None}
        ),
    )

    listings: list[DirectoryListingItem] = []
    for listing_row in listing_rows:
        product = listing_row.get("products")
        if listing_row.get("product_id") is not None:
            # Canonical listings never fall back to the standalone detail URL.
            # Omit them if their product relation is missing or inactive.
            if not isinstance(product, dict):
                continue
            if str(product.get("status") or "") != "active":
                continue
        product_name = (
            str(product.get("name") or "Listing") if isinstance(product, dict) else "Listing"
        )
        product_slug = product.get("slug") if isinstance(product, dict) else None
        category = product.get("categories") if isinstance(product, dict) else None
        category_slug = (
            str(category["slug"]) if isinstance(category, dict) and category.get("slug") else None
        )
        category_name = (
            str(category["name"]) if isinstance(category, dict) and category.get("name") else None
        )
        fulfilment_mode = str(listing_row.get("fulfilment_mode") or "stocked")
        other = other_offers.get(str(listing_row.get("product_id") or ""))
        listings.append(
            DirectoryListingItem(
                id=str(listing_row["id"]),
                title=_listing_title(listing_row, product_name),
                product_slug=str(product_slug) if product_slug else None,
                category_slug=category_slug,
                category_name=category_name,
                price_ngwee=int(listing_row.get("price_ngwee") or 0),
                condition=str(listing_row.get("condition") or "new"),
                product_class=str(listing_row.get("product_class") or "A"),
                sale_unit=str(listing_row.get("sale_unit") or "each"),
                unit_step_milli=int(listing_row.get("unit_step_milli") or 1000),
                min_steps=int(listing_row.get("min_steps") or 1),
                fulfilment_mode=fulfilment_mode,
                lead_time_days=(
                    int(listing_row["lead_time_days"])
                    if listing_row.get("lead_time_days") is not None
                    else None
                ),
                in_stock=is_listing_available(
                    str(listing_row.get("stock_mode") or ""),
                    listing_row.get("stock_qty"),
                    min_steps=int(listing_row.get("min_steps") or 1),
                    moq=int(listing_row.get("moq") or 1),
                    product_class=str(listing_row.get("product_class") or "A"),
                    fulfilment_mode=fulfilment_mode,
                    vendor_capacity_per_week=(
                        int(listing_row["vendor_capacity_per_week"])
                        if listing_row.get("vendor_capacity_per_week") is not None
                        else None
                    ),
                ),
                image_public_id=images_by_listing.get(str(listing_row["id"])),
                delivery_available=delivery_available,
                pickup_available=pickup_available,
                other_offers_count=other[0] if other else 0,
                other_min_price_ngwee=other[1] if other else None,
            )
        )

    rating_avg, rating_count = _aggregate_vendor_ratings(client, [vendor_id]).get(
        vendor_id, (None, 0)
    )
    services = _fetch_vendor_services(client, vendor_id)
    events = _fetch_vendor_events(client, vendor_id)
    # Demo-only storefronts are hidden on the public directory (D25 / VC-P06).
    if not listings and not services and not events and demo_listing_ids:
        raise AppError("vendor.not_found", "Vendor not found", 404)
    order_count = _count_completed_orders(client, vendor_id)

    # Founder rule: a section shows only when its feature is ON and the shop
    # has at least one live item in it. A switched-off section sends no items.
    flags = _section_flags(client)
    shown_listings = listings if flags["products"] else []
    shown_services = services if flags["services"] else []
    shown_events = events if flags["events"] else []
    clips = (
        _fetch_vendor_clips(
            client,
            vendor_id,
            ClipAuthor(
                kind="business", slug=str(row["slug"]), display_name=str(row["display_name"])
            ),
        )
        if flags["clips"]
        else []
    )
    offers: list[VendorOfferItem] = []  # no coupons table yet (seam)

    return VendorProfileResponse(
        vendor=VendorProfileDetail(
            id=vendor_id,
            slug=str(row["slug"]),
            display_name=str(row["display_name"]),
            description=row.get("description"),
            logo_url=row.get("logo_url"),
            cover_url=row.get("cover_url"),
            whatsapp_msisdn=row.get("whatsapp_msisdn"),
            brand_theme=read_brand_theme(row.get("brand_theme")),
            preferred_badge=preferred_badge,
            kyc_tier=effective_tier,
            commercial_tier=_parse_commercial_tier(row.get("commercial_tier")),
            verified=_is_verified(effective_tier, preferred_badge),
            order_count=order_count,
            location=location,
            locations=locations,
            created_at=row.get("created_at"),
        ),
        listings=shown_listings,
        services=shown_services,
        events=shown_events,
        reviews_summary=ReviewsSummary(rating_avg=rating_avg, rating_count=rating_count),
        business=_business_summary(client, row),
        clips=clips,
        offers=offers,
        offers_enabled=flags["offers"],
        sections=BusinessSections(
            products=bool(shown_listings),
            services=bool(shown_services),
            events=bool(shown_events),
            offers=bool(offers),
            clips=bool(clips),
        ),
    )


ELSEWHERE_LIMIT = 8


class ElsewhereProduct(BaseModel):
    listing_id: str
    title: str
    product_slug: str | None = None
    price_ngwee: int
    in_stock: bool
    image_public_id: str | None = None
    vendor_slug: str
    vendor_name: str


class ElsewhereService(BaseModel):
    id: str
    title: str
    from_price_ngwee: int | None = None
    bookable: bool = False
    booking_price_ngwee: int | None = None
    image_public_id: str | None = None
    vendor_slug: str
    vendor_name: str


class ElsewhereEvent(BaseModel):
    id: str
    slug: str
    title: str
    image_public_id: str | None = None
    next_starts_at: datetime | None = None
    vendor_slug: str
    vendor_name: str


class ElsewhereResponse(BaseModel):
    """Related items from OTHER shops for the Business Home rails.

    Never the shop itself, never wholesale, never demo listings, and only from
    active shops — the customer always has somewhere else to look.
    """

    products: list[ElsewhereProduct] = Field(default_factory=list)
    services: list[ElsewhereService] = Field(default_factory=list)
    events: list[ElsewhereEvent] = Field(default_factory=list)


def _first_image(raw: Any) -> str | None:
    image = raw[0] if isinstance(raw, list) and raw else None
    return str(image) if isinstance(image, str) and image else None


def _other_vendor(row: dict[str, Any], key: str = "vendors") -> dict[str, Any] | None:
    vendor = row.get(key)
    if isinstance(vendor, dict) and vendor.get("status") == "active" and vendor.get("slug"):
        return vendor
    return None


def _focus_product(client: Any, slug: str | None) -> dict[str, Any] | None:
    if not slug:
        return None
    row = (
        client.table("products")
        .select("id, category_id, status")
        .eq("slug", slug)
        .maybe_single()
        .execute()
    ).data
    return row if isinstance(row, dict) and row.get("category_id") else None


def _elsewhere_products(
    client: Any, vendor_id: str, focus_product_slug: str | None = None
) -> list[ElsewhereProduct]:
    focus = _focus_product(client, focus_product_slug)
    own = (
        client.table("vendor_listings")
        .select("product_id, wholesale, products(category_id)")
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .execute()
    )
    own_rows = [r for r in (own.data or []) if isinstance(r, dict) and not r.get("wholesale")]
    own_products = {str(r["product_id"]) for r in own_rows if r.get("product_id")}
    category_ids = sorted(
        {
            str(r["products"]["category_id"])
            for r in own_rows
            if isinstance(r.get("products"), dict) and r["products"].get("category_id")
        }
    )
    if focus is not None:
        # On a product page: the same kind of thing, from other shops, never
        # the product being viewed (that is the comparison table's job).
        category_ids = [str(focus["category_id"])]
        own_products.add(str(focus["id"]))
    if not category_ids:
        return []
    candidates = (
        client.table("products")
        .select("id, slug, name, status, category_id")
        .in_("category_id", category_ids)
        .eq("status", "active")
        .limit(60)
        .execute()
    )
    products = {
        str(p["id"]): p
        for p in (candidates.data or [])
        if isinstance(p, dict) and p.get("id") and str(p["id"]) not in own_products
    }
    if not products:
        return []
    listing_rows = (
        client.table("vendor_listings")
        .select(
            "id, product_id, vendor_id, price_ngwee, wholesale, stock_mode, stock_qty, "
            "min_steps, moq, product_class, fulfilment_mode, vendor_capacity_per_week, "
            "vendors!inner(slug, display_name, status)"
        )
        .in_("product_id", list(products))
        .eq("status", "active")
        .execute()
    ).data or []
    rows = [
        r
        for r in listing_rows
        if isinstance(r, dict)
        and str(r.get("vendor_id") or "") != vendor_id
        and not r.get("wholesale")
        and _other_vendor(r) is not None
        and isinstance(r.get("price_ngwee"), int)
    ]
    demo = fetch_demo_listing_ids(client, [str(r["id"]) for r in rows if r.get("id")])
    demo_vendors = fetch_demo_only_vendor_ids(
        client, [str(r["vendor_id"]) for r in rows if r.get("vendor_id")]
    )
    cheapest: dict[str, dict[str, Any]] = {}
    for r in rows:
        if str(r.get("id") or "") in demo:
            continue
        if str(r.get("vendor_id") or "") in demo_vendors:
            continue
        pid = str(r["product_id"])
        if pid not in cheapest or r["price_ngwee"] < cheapest[pid]["price_ngwee"]:
            cheapest[pid] = r
    picked = sorted(cheapest.values(), key=lambda r: (r["price_ngwee"], str(r["id"])))
    picked = picked[:ELSEWHERE_LIMIT]
    images: dict[str, str] = {}
    if picked:
        image_rows = (
            client.table("listing_images")
            .select("listing_id, cloudinary_public_id, position")
            .in_("listing_id", [str(r["id"]) for r in picked])
            .order("position")
            .execute()
        ).data or []
        for img in image_rows:
            lid = str(img.get("listing_id") or "")
            pub = img.get("cloudinary_public_id")
            if lid and lid not in images and isinstance(pub, str) and pub:
                images[lid] = pub
    out: list[ElsewhereProduct] = []
    for r in picked:
        product = products[str(r["product_id"])]
        vendor = r["vendors"]
        out.append(
            ElsewhereProduct(
                listing_id=str(r["id"]),
                title=str(product.get("name") or ""),
                product_slug=str(product["slug"]) if product.get("slug") else None,
                price_ngwee=int(r["price_ngwee"]),
                in_stock=is_listing_available(
                    str(r.get("stock_mode") or ""),
                    r.get("stock_qty"),
                    min_steps=int(r.get("min_steps") or 1),
                    moq=int(r.get("moq") or 1),
                    product_class=str(r.get("product_class") or "A"),
                    fulfilment_mode=str(r.get("fulfilment_mode") or "stocked"),
                    vendor_capacity_per_week=(
                        int(r["vendor_capacity_per_week"])
                        if r.get("vendor_capacity_per_week") is not None
                        else None
                    ),
                ),
                image_public_id=images.get(str(r["id"])),
                vendor_slug=str(vendor["slug"]),
                vendor_name=str(vendor.get("display_name") or ""),
            )
        )
    return out


def _elsewhere_services(
    client: Any, vendor_id: str, focus_service_id: str | None = None
) -> list[ElsewhereService]:
    own_query = client.table("services").select("category").eq("vendor_id", vendor_id)
    if focus_service_id:
        own_query = own_query.eq("id", focus_service_id)
    own = own_query.eq("status", "active").execute()
    categories = sorted(
        {str(r["category"]) for r in (own.data or []) if isinstance(r, dict) and r.get("category")}
    )
    if not categories:
        return []
    rows = (
        client.table("services")
        .select(
            "id, vendor_id, title, from_price_ngwee, bookable, booking_price_ngwee, "
            "portfolio_images, status, vendors!inner(slug, display_name, status)"
        )
        .in_("category", categories)
        .eq("status", "active")
        .limit(40)
        .execute()
    ).data or []
    service_ids = [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
    demo_services = fetch_demo_service_ids(client, service_ids)
    out: list[ElsewhereService] = []
    for r in rows:
        if not isinstance(r, dict) or str(r.get("vendor_id") or "") == vendor_id:
            continue
        if str(r.get("id") or "") in demo_services:
            continue
        vendor = _other_vendor(r)
        if vendor is None:
            continue
        price = r.get("from_price_ngwee")
        out.append(
            ElsewhereService(
                id=str(r["id"]),
                title=str(public_service_row(r).get("title") or ""),
                from_price_ngwee=int(price) if price is not None else None,
                bookable=bool(r.get("bookable")),
                booking_price_ngwee=(
                    int(r["booking_price_ngwee"])
                    if r.get("bookable") and r.get("booking_price_ngwee") is not None
                    else None
                ),
                image_public_id=_first_image(r.get("portfolio_images")),
                vendor_slug=str(vendor["slug"]),
                vendor_name=str(vendor.get("display_name") or ""),
            )
        )
        if len(out) >= ELSEWHERE_LIMIT:
            break
    return out


def _elsewhere_events(client: Any, vendor_id: str) -> list[ElsewhereEvent]:
    rows = (
        client.table("events")
        .select(
            "id, slug, title, images, status, organiser_vendor_id, "
            "vendors!inner(slug, display_name, status)"
        )
        .eq("status", "published")
        .limit(40)
        .execute()
    ).data or []
    event_ids = [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
    demo_events = fetch_demo_event_ids(client, event_ids)
    candidates: list[tuple[VendorEventItem, dict[str, Any]]] = []
    for r in rows:
        if not isinstance(r, dict) or str(r.get("organiser_vendor_id") or "") == vendor_id:
            continue
        if str(r.get("id") or "") in demo_events:
            continue
        vendor = _other_vendor(r)
        if vendor is None or not r.get("id"):
            continue
        candidates.append(
            (
                VendorEventItem(
                    id=str(r["id"]),
                    slug=str(r.get("slug") or ""),
                    title=str(r.get("title") or ""),
                    image_public_id=_first_image(r.get("images")),
                ),
                vendor,
            )
        )
    vendors_by_event = {item.id: vendor for item, vendor in candidates}
    live = _keep_live_events(client, [item for item, _ in candidates])
    return [
        ElsewhereEvent(
            **item.model_dump(),
            vendor_slug=str(vendors_by_event[item.id]["slug"]),
            vendor_name=str(vendors_by_event[item.id].get("display_name") or ""),
        )
        for item in live[:ELSEWHERE_LIMIT]
    ]


def _uuid_or_none(value: str | None) -> str | None:
    """`services.id` is a uuid column: a malformed id is ignored, not a 500."""
    if not value:
        return None
    try:
        return str(UUID(value.strip()))
    except ValueError:
        return None


def build_elsewhere(
    client: Any,
    slug: str,
    *,
    product_slug: str | None = None,
    service_id: str | None = None,
) -> ElsewhereResponse:
    """Items from other shops. `product_slug` / `service_id` narrow the rail to
    the thing a detail page is showing (same category, other shops)."""
    vendor = (
        client.table("vendors").select("id, status").eq("slug", slug).maybe_single().execute()
    ).data
    if not isinstance(vendor, dict) or vendor.get("status") != "active":
        raise AppError("vendor.not_found", "Vendor not found", 404)
    vendor_id = str(vendor["id"])
    return ElsewhereResponse(
        products=_elsewhere_products(client, vendor_id, product_slug),
        services=_elsewhere_services(client, vendor_id, service_id),
        events=_elsewhere_events(client, vendor_id),
    )


def _branch_link(sibling: Any, *, now: datetime | None = None) -> BranchLink | None:
    if not isinstance(sibling, dict) or not sibling.get("slug"):
        return None
    locations = sibling.get("vendor_locations") or []
    location = locations[0] if locations and isinstance(locations[0], dict) else {}
    hours = location.get("hours")
    has_hours = isinstance(hours, dict) and bool(hours)
    lat = location.get("lat")
    lng = location.get("lng")
    lat_f = float(lat) if isinstance(lat, int | float) and not isinstance(lat, bool) else None
    lng_f = float(lng) if isinstance(lng, int | float) and not isinstance(lng, bool) else None
    map_url = location.get("map_url")
    if not (isinstance(map_url, str) and map_url.startswith("https://")):
        map_url = (
            f"https://www.google.com/maps/search/?api=1&query={lat_f},{lng_f}"
            if lat_f is not None and lng_f is not None
            else None
        )
    phone = sibling.get("contact_phone") or sibling.get("whatsapp_msisdn")
    return BranchLink(
        slug=str(sibling["slug"]),
        display_name=str(sibling.get("display_name") or sibling["slug"]),
        landmark=location.get("landmark") or None,
        address=location.get("address") or None,
        lat=lat_f,
        lng=lng_f,
        hours=hours if isinstance(hours, dict) else {},
        open_now=is_open_at(hours, now or datetime.now(LUSAKA_TZ)) if has_hours else None,
        phone=str(phone) if phone else None,
        map_url=map_url,
    )


def _business_summary(client: Any, row: dict[str, Any]) -> BusinessSummary | None:
    """Parent business + other live branches. Never fails the storefront."""
    business_id = row.get("business_id")
    if not business_id:
        return None
    try:
        if not multi_branch_enabled(client):
            return None
        siblings = (
            client.table("vendors")
            .select(
                "id, slug, display_name, status, branch_status, contact_phone, whatsapp_msisdn, "
                "vendor_locations(landmark, lat, lng, hours, address, map_url)"
            )
            .eq("business_id", str(business_id))
            .neq("id", str(row.get("id")))
            .eq("status", "active")
            .eq("branch_status", "approved")
            .order("display_name")
            .limit(20)
            .execute()
            .data
        ) or []
        if not siblings:
            return None
        private = shops_with_private_numbers(client, [str(item["id"]) for item in siblings])
        siblings = [
            {**public_shop_row(item), "contact_phone": None, "whatsapp_msisdn": None}
            if str(item["id"]) in private
            else item
            for item in siblings
        ]
        business = (
            client.table("vendor_businesses")
            .select("legal_name")
            .eq("id", str(business_id))
            .limit(1)
            .execute()
            .data
        ) or []
    except Exception:  # noqa: BLE001 — optional enrichment
        return None
    name = business[0].get("legal_name") if business and isinstance(business[0], dict) else None
    links = [link for link in (_branch_link(sibling) for sibling in siblings) if link]
    if not links:
        return None
    return BusinessSummary(
        name=public_shop_name(name or row.get("display_name")), other_branches=links
    )


def _rate_limit_directory_read(request: Request, supabase: _ServiceClient) -> None:
    """Per-IP ceiling on the public directory reads (hardening). Fail-open on limiter outage."""
    try:
        allowed, retry_after = bump_rate_counter(
            scope=PUBLIC_DIRECTORY_READ.scope,
            key=f"directory:{get_client_ip(request)}",
            window=PUBLIC_DIRECTORY_READ.window,
            limit=PUBLIC_DIRECTORY_READ.limit,
            client=supabase.client,
        )
    except Exception:
        logger.warning("directory.rate_limit_unavailable", exc_info=True)
        return
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="directory.errors.rateLimited",
            message="Too many directory requests",
        )


@router.get("", response_model=DirectoryListResponse)
def list_directory(
    request: Request,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
    q: Annotated[str | None, Query(max_length=200)] = None,
    category: Annotated[str | None, Query(max_length=200)] = None,
    location: Annotated[str | None, Query(max_length=200)] = None,
    badges: Annotated[str | None, Query(max_length=50)] = None,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    radius_km: Annotated[float | None, Query(gt=0, le=500)] = None,
    open_now: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> DirectoryListResponse:
    _rate_limit_directory_read(request, supabase)
    if (lat is None) ^ (lng is None):
        raise AppError("invalid_location", "Both lat and lng are required for geo filters", 400)
    if radius_km is not None and (lat is None or lng is None):
        raise AppError("invalid_location", "radius_km requires lat and lng", 400)

    return list_directory_vendors(
        supabase.client,
        q=_sanitize_query(q),
        category=_sanitize_query(category),
        location=_sanitize_query(location),
        badges=_parse_badges(badges),
        lat=lat,
        lng=lng,
        radius_km=radius_km,
        open_now=open_now,
        page=page,
        page_size=page_size,
    )


@router.get("/{slug}", response_model=VendorProfileResponse)
def get_directory_vendor(
    slug: str,
    request: Request,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> VendorProfileResponse | RedirectResponse:
    _rate_limit_directory_read(request, supabase)
    cleaned = _sanitize_query(slug)
    if not cleaned:
        raise AppError("vendor.not_found", "Vendor not found", 404)
    profile = get_vendor_profile(supabase.client, cleaned)
    if isinstance(profile, VendorProfileResponse) and profile.listings:
        # W8: offer pills on the storefront grid, from the vendor's live offers.
        badges = vendor_listing_badges(supabase.client, profile.vendor.id)
        if badges:
            for listing in profile.listings:
                listing.offer_badge = badges.get(listing.id.lower())
    return profile


@router.get("/{slug}/elsewhere", response_model=ElsewhereResponse)
def get_directory_vendor_elsewhere(
    slug: str,
    request: Request,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
    product: Annotated[str | None, Query(max_length=200)] = None,
    service: Annotated[str | None, Query(max_length=64)] = None,
) -> ElsewhereResponse:
    _rate_limit_directory_read(request, supabase)
    cleaned = _sanitize_query(slug)
    if not cleaned:
        raise AppError("vendor.not_found", "Vendor not found", 404)
    return build_elsewhere(
        supabase.client,
        cleaned,
        # Exact-match filters (`eq`), not patterns: only trim.
        product_slug=(product or "").strip() or None,
        service_id=_uuid_or_none(service),
    )
