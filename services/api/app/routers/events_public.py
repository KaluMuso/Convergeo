from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, Protocol
from zoneinfo import ZoneInfo

from app.core.ratelimit import bump_rate_counter, get_client_ip, raise_rate_limited
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.events.access import (
    issue_event_access_proof,
    verify_access_code,
    verify_event_access_proof,
)
from app.services.events.archetypes import (
    ARCHETYPES,
    EventArchetype,
    public_details,
    resolve_archetype,
)
from app.services.events.date_windows import (
    DateWindow,
    instance_in_bounds,
    is_stale_start,
    window_bounds,
)
from app.services.events.fees import EVENT_TICKETS_RATE_BPS
from app.services.events.ranking import (
    NEAR_ME_DEFAULT_KM,
    browse_rank_tuple,
    is_selling_fast,
    within_near_me_radius,
)
from app.services.events.timing import instance_display_end
from app.services.events.type_policy import normalize_event_type, normalize_visibility
from app.services.listings.demo import has_non_genuine_media, is_staging_synthetic_slug
from app.services.rfq.public_numbers import without_private_numbers
from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/events", tags=["events"])

LUSAKA_TZ = ZoneInfo("Africa/Lusaka")

EVENT_CATEGORIES = (
    "workshops",
    "comedy-theatre",
    "pop-up-dinners",
    "cultural-arts",
    "lifestyle-community",
    "free-rsvp",
)

EventCategory = str

SOLD_TICKET_STATUSES = frozenset({"issued", "checked_in"})


class _ServiceClient(Protocol):
    @property
    def client(self) -> Any: ...


class EventOrganiserResponse(BaseModel):
    id: str
    slug: str
    display_name: str
    preferred_badge: bool = False
    landmark: str | None = None
    logo_url: str | None = None
    description: str | None = None


class EventCoHostResponse(BaseModel):
    """Co-host of a collaboration event (never carries the revenue split)."""

    slug: str
    display_name: str
    logo_url: str | None = None


class EventInstanceResponse(BaseModel):
    id: str
    starts_at: datetime
    # Effective end time: the instance's ends_at, or starts_at + default duration
    # when unset (always populated so clients need no fallback of their own).
    ends_at: datetime
    capacity: int
    spots_sold: int
    spots_remaining: int
    is_sold_out: bool


class PriceTierResponse(BaseModel):
    min_qty: int
    price_ngwee: int


class TicketTypeResponse(BaseModel):
    id: str
    kind: Literal["fixed", "tier", "free_rsvp"]
    name: str
    price_ngwee: int
    qty_cap: int | None = None
    tickets_sold: int = 0
    is_sold_out: bool = False
    is_free: bool = False
    # When true the buyer must name each attendee at purchase (M10-P11). Applies to
    # paid and free types alike; enforced server-side in the purchase path.
    attendee_named: bool = False
    # Optional discount config (M10-P12) so the buyer sees *why* the resolved price
    # is lower. The authoritative price is still resolved server-side at checkout.
    early_bird_price_ngwee: int | None = None
    early_bird_until: datetime | None = None
    tiers: list[PriceTierResponse] = Field(default_factory=list)
    perks: str | None = None


class EventBrowseItem(BaseModel):
    id: str
    slug: str
    title: str
    venue: str | None = None
    images: list[str] = Field(default_factory=list)
    category: str | None = None
    event_type: str = "standard"
    archetype: EventArchetype = "generic"
    next_starts_at: datetime | None = None
    min_price_ngwee: int | None = None
    is_free: bool = False
    spots_sold: int = 0
    spots_total: int = 0
    is_sold_out: bool = False
    is_selling_fast: bool = False
    city: str | None = None
    organiser: EventOrganiserResponse


EventSort = Literal["soonest", "price_asc", "popular", "verified"]


def sort_events(items: list[EventBrowseItem], sort: str) -> list[EventBrowseItem]:
    """Post-sort of browse results; ``soonest`` keeps the existing order."""
    if sort == "price_asc":
        return sorted(
            items,
            key=lambda item: (0 if item.is_free else 1, item.min_price_ngwee or 0),
        )
    if sort == "popular":
        return sorted(items, key=lambda item: item.spots_sold, reverse=True)
    if sort == "verified":
        return sorted(items, key=lambda item: not item.organiser.preferred_badge)
    return list(items)


class EventBrowseResponse(BaseModel):
    items: list[EventBrowseItem]
    total: int
    categories: list[str] = Field(default_factory=lambda: list(EVENT_CATEGORIES))
    archetypes: list[str] = Field(default_factory=lambda: [str(a) for a in ARCHETYPES])
    calendar_dates: list[str] = Field(default_factory=list)


class EventDetailResponse(BaseModel):
    id: str
    slug: str
    title: str
    description: str | None = None
    venue: str | None = None
    lat: float | None = None
    lng: float | None = None
    landmark: str | None = None
    images: list[str] = Field(default_factory=list)
    category: str | None = None
    event_type: str = "standard"
    # Presentation template + validated optional content (spec: event-type-templates.md).
    archetype: EventArchetype = "generic"
    archetype_details: dict[str, Any] = Field(default_factory=dict)
    visibility: Literal["public", "unlisted", "private"] = "public"
    age_restriction: int | None = None
    platform_fee_payer: Literal["organiser", "buyer"] = "organiser"
    # Buyer pass-through fee rate (bps of the ticket line) — the same constant the
    # ticket purchase charges with, so the UI never re-hard-codes it.
    platform_fee_bps: int = EVENT_TICKETS_RATE_BPS
    id_check_enabled: bool = False
    instances: list[EventInstanceResponse] = Field(default_factory=list)
    ticket_types: list[TicketTypeResponse] = Field(default_factory=list)
    min_price_ngwee: int | None = None
    is_free: bool = False
    is_sold_out: bool = False
    organiser: EventOrganiserResponse
    co_host: EventCoHostResponse | None = None
    refund_policy_key: str | None = None


class EventAccessUnlockRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)


class EventAccessUnlockResponse(BaseModel):
    access_proof: str
    expires_at: datetime


def parse_starts_at(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=ZoneInfo("UTC"))
        return value
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=ZoneInfo("UTC"))
        return parsed
    raise ValueError(f"Unsupported datetime value: {value!r}")


def _parse_ends_at(row: dict[str, Any]) -> datetime | None:
    """Parse an instance row's optional ends_at (NULL for pre-0035 rows)."""
    raw = row.get("ends_at")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    return parse_starts_at(raw)


def instance_in_window(starts_at: datetime, window: DateWindow, ref: datetime) -> bool:
    bounds = window_bounds(window, on_date=None, ref=ref)
    if bounds is None:
        return True
    return instance_in_bounds(starts_at, bounds)


def order_instances(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(rows, key=lambda row: parse_starts_at(row["starts_at"]))


def _parse_images(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item.strip()]


def _parse_organiser(vendor_row: dict[str, Any] | None) -> EventOrganiserResponse:
    if vendor_row is None:
        return EventOrganiserResponse(id="", slug="", display_name="")
    locations = vendor_row.get("vendor_locations")
    landmark: str | None = None
    if isinstance(locations, list) and locations:
        first = locations[0]
        if isinstance(first, dict):
            raw = first.get("landmark")
            if isinstance(raw, str) and raw.strip():
                landmark = raw.strip()
    return EventOrganiserResponse(
        id=str(vendor_row.get("id") or ""),
        slug=str(vendor_row.get("slug") or ""),
        display_name=str(vendor_row.get("display_name") or ""),
        preferred_badge=bool(vendor_row.get("preferred_badge")),
        landmark=landmark,
        logo_url=(str(vendor_row.get("logo_url")) if vendor_row.get("logo_url") else None),
        description=(str(vendor_row.get("description")) if vendor_row.get("description") else None),
    )


def _ticket_counts_by_instance(ticket_rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in ticket_rows:
        status = str(row.get("status") or "")
        if status not in SOLD_TICKET_STATUSES:
            continue
        instance_id = row.get("instance_id")
        if instance_id is None:
            continue
        key = str(instance_id)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _ticket_counts_by_type(ticket_rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in ticket_rows:
        status = str(row.get("status") or "")
        if status not in SOLD_TICKET_STATUSES:
            continue
        ticket_type_id = row.get("ticket_type_id")
        if ticket_type_id is None:
            continue
        key = str(ticket_type_id)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _build_instance_response(
    row: dict[str, Any],
    *,
    spots_sold: int,
) -> EventInstanceResponse:
    capacity = int(row.get("capacity") or 0)
    remaining = max(capacity - spots_sold, 0)
    starts_at = parse_starts_at(row["starts_at"])
    return EventInstanceResponse(
        id=str(row["id"]),
        starts_at=starts_at,
        ends_at=instance_display_end(starts_at, _parse_ends_at(row)),
        capacity=capacity,
        spots_sold=spots_sold,
        spots_remaining=remaining,
        is_sold_out=capacity > 0 and spots_sold >= capacity,
    )


def _build_ticket_type_response(
    row: dict[str, Any],
    *,
    tickets_sold: int,
    tiers: list[dict[str, Any]] | None = None,
) -> TicketTypeResponse:
    tiers = tiers or []
    kind = str(row.get("kind") or "fixed")
    if kind not in {"fixed", "tier", "free_rsvp"}:
        kind = "fixed"
    price_ngwee = int(row.get("price_ngwee") or 0)
    qty_cap = row.get("qty_cap")
    qty_cap_int = int(qty_cap) if qty_cap is not None else None
    is_free = kind == "free_rsvp" or price_ngwee == 0
    is_sold_out = qty_cap_int is not None and tickets_sold >= qty_cap_int
    # Discounts are meaningless on a free type (and the write API forbids setting
    # them there), so only surface them for paid types.
    early_bird_price = row.get("early_bird_price_ngwee")
    early_bird_until = row.get("early_bird_until")
    return TicketTypeResponse(
        id=str(row["id"]),
        kind=kind,  # type: ignore[arg-type]
        name=str(row.get("name") or ""),
        price_ngwee=price_ngwee,
        qty_cap=qty_cap_int,
        tickets_sold=tickets_sold,
        is_sold_out=is_sold_out,
        is_free=is_free,
        attendee_named=bool(row.get("attendee_named", False)),
        early_bird_price_ngwee=(
            int(early_bird_price) if not is_free and early_bird_price is not None else None
        ),
        early_bird_until=early_bird_until if not is_free and early_bird_until else None,
        tiers=(
            []
            if is_free
            else [
                PriceTierResponse(
                    min_qty=int(tier["min_qty"]),
                    price_ngwee=int(tier["price_ngwee"]),
                )
                for tier in tiers
            ]
        ),
        perks=(
            str(row["perks"]).strip()
            if isinstance(row.get("perks"), str) and str(row.get("perks")).strip()
            else None
        ),
    )


def _event_is_free(ticket_type_rows: list[dict[str, Any]]) -> bool:
    if not ticket_type_rows:
        return False
    return all(
        str(row.get("kind") or "") == "free_rsvp" or int(row.get("price_ngwee") or 0) == 0
        for row in ticket_type_rows
    )


def _min_price_ngwee(ticket_type_rows: list[dict[str, Any]]) -> int | None:
    prices = [
        int(row["price_ngwee"])
        for row in ticket_type_rows
        if row.get("price_ngwee") is not None and int(row["price_ngwee"]) > 0
    ]
    if not prices:
        return None
    return min(prices)


def _category_family(client: Any) -> dict[str, set[str]]:
    """Map each slug to itself plus descendant slugs (one parent level)."""
    family, _parents = _load_category_taxonomy(client)
    return family


def _load_category_taxonomy(client: Any) -> tuple[dict[str, set[str]], list[str]]:
    """Return (family map, parent slugs in sort order) from event_categories."""
    family: dict[str, set[str]] = {}
    parents: list[str] = []
    try:
        response = (
            client.table("event_categories")
            .select("slug, parent_slug, sort, status, show_in_customer")
            .order("sort")
            .execute()
        )
        rows = [row for row in (response.data or []) if isinstance(row, dict)]
    except Exception:
        return family, list(EVENT_CATEGORIES)
    for row in rows:
        slug = str(row.get("slug") or "")
        if not slug:
            continue
        # Admin-controlled taxonomy: blocked/draft or vendor-only categories are not offered
        # as customer browse filters (their events stay listed under "all").
        if row.get("status", "published") != "published" or row.get("show_in_customer") is False:
            continue
        family.setdefault(slug, set()).add(slug)
        parent = row.get("parent_slug")
        if isinstance(parent, str) and parent:
            family.setdefault(parent, set()).add(parent)
            family[parent].add(slug)
        else:
            parents.append(slug)
    if "free-rsvp" not in parents:
        parents.append("free-rsvp")
    return family, parents or list(EVENT_CATEGORIES)


def _matches_category(
    category: EventCategory | None,
    *,
    ticket_type_rows: list[dict[str, Any]],
    event_category: str | None,
    family: dict[str, set[str]] | None = None,
) -> bool:
    if category is None:
        return True
    if category == "free-rsvp":
        return _event_is_free(ticket_type_rows)
    if event_category == category:
        return True
    if family and event_category:
        return event_category in family.get(category, set())
    return False


def _upcoming_instances(
    instance_rows: list[dict[str, Any]],
    *,
    now: datetime,
) -> list[dict[str, Any]]:
    upcoming: list[dict[str, Any]] = []
    for row in instance_rows:
        starts_at = parse_starts_at(row["starts_at"])
        # Keep an instance until it ENDS, not when it starts — an in-progress
        # event should stay discoverable. ends_at falls back to starts_at + 2h.
        end = instance_display_end(starts_at, _parse_ends_at(row))
        if end >= now and not is_stale_start(starts_at, end, now):
            upcoming.append(row)
    return order_instances(upcoming)


def _instance_is_sold_out(row: dict[str, Any], *, tickets_by_instance: dict[str, int]) -> bool:
    capacity = int(row.get("capacity") or 0)
    if capacity <= 0:
        return False
    sold = tickets_by_instance.get(str(row["id"]), 0)
    return sold >= capacity


def _ticket_types_sold_out(
    ticket_type_rows: list[dict[str, Any]],
    *,
    tickets_by_type: dict[str, int],
) -> bool:
    capped = [row for row in ticket_type_rows if row.get("qty_cap") is not None]
    if not capped:
        return False
    return all(tickets_by_type.get(str(row["id"]), 0) >= int(row["qty_cap"]) for row in capped)


def _event_sold_out(
    instance_rows: list[dict[str, Any]],
    ticket_type_rows: list[dict[str, Any]],
    *,
    tickets_by_instance: dict[str, int],
    tickets_by_type: dict[str, int],
    only_upcoming: bool,
    now: datetime,
) -> bool:
    scoped_instances = (
        _upcoming_instances(instance_rows, now=now)
        if only_upcoming
        else order_instances(instance_rows)
    )
    if not scoped_instances:
        return False
    if all(
        _instance_is_sold_out(row, tickets_by_instance=tickets_by_instance)
        for row in scoped_instances
    ):
        return True
    return _ticket_types_sold_out(ticket_type_rows, tickets_by_type=tickets_by_type)


def _browse_item_sold_out(
    next_instance: dict[str, Any],
    ticket_type_rows: list[dict[str, Any]],
    *,
    tickets_by_instance: dict[str, int],
    tickets_by_type: dict[str, int],
) -> bool:
    if _instance_is_sold_out(next_instance, tickets_by_instance=tickets_by_instance):
        return True
    return _ticket_types_sold_out(ticket_type_rows, tickets_by_type=tickets_by_type)


_VENDOR_JOIN = (
    "organiser_vendor_id, vendors!inner("
    "id, slug, display_name, preferred_badge, logo_url, description, status, "
    "vendor_locations(landmark)"
    ")"
)


def _fetch_published_events(client: Any) -> list[dict[str, Any]]:
    base = (
        "id, slug, title, description, venue, lat, lng, images, status, "
        "category_slug, landmark, event_type, city, "
    )

    def run(extra: str) -> Any:
        return (
            client.table("events")
            .select(f"{base}{extra}{_VENDOR_JOIN}")
            .eq("status", "published")
            # Browse shows only public events; unlisted/private are excluded here and
            # reachable only by direct slug (detail endpoint, access-gated).
            .eq("visibility", "public")
            # D9: no unverified public listings — organiser storefront must be active.
            .eq("vendors.status", "active")
            .execute()
        )

    try:
        response = run("archetype, ")
    except Exception:
        # API deployed before the archetype migration: derive from category only.
        response = run("")
    rows = response.data or []
    return [row for row in rows if isinstance(row, dict) and not _is_non_genuine_event(row)]


def _is_non_genuine_event(row: dict[str, Any]) -> bool:
    """Staging synthetic (stg-rv-*) or demo events must never surface off the staging plane."""
    return is_staging_synthetic_slug(row.get("slug")) or has_non_genuine_media(row.get("images"))


def _fetch_event_by_slug(client: Any, slug: str) -> dict[str, Any] | None:
    base = (
        "id, slug, title, description, venue, lat, lng, images, status, "
        "category_slug, landmark, event_type, visibility, "
        "age_restriction, platform_fee_payer, id_check_enabled, refund_policy_key, city, "
    )

    def run(extra: str) -> Any:
        return (
            client.table("events")
            .select(f"{base}{extra}{_VENDOR_JOIN}")
            .eq("slug", slug)
            .eq("status", "published")
            .eq("vendors.status", "active")
            # No visibility filter: unlisted (direct-link) and private (access-gated)
            # events are found here; access enforcement happens in build_detail_response.
            .maybe_single()
            .execute()
        )

    try:
        response = run("archetype, archetype_details, ")
    except Exception:
        # API deployed before the archetype migration: no override, no details.
        response = run("")
    if response is None:
        return None
    row = response.data
    if not isinstance(row, dict) or _is_non_genuine_event(row):
        return None
    return row


def _fetch_instances(client: Any, event_ids: list[str]) -> list[dict[str, Any]]:
    if not event_ids:
        return []
    response = (
        client.table("event_instances")
        .select("id, event_id, starts_at, ends_at, capacity")
        .in_("event_id", event_ids)
        .order("starts_at")
        .execute()
    )
    return [row for row in (response.data or []) if isinstance(row, dict)]


def _fetch_ticket_types(client: Any, event_ids: list[str]) -> list[dict[str, Any]]:
    if not event_ids:
        return []
    response = (
        client.table("ticket_types")
        .select(
            "id, event_id, kind, name, price_ngwee, qty_cap, attendee_named, "
            "early_bird_price_ngwee, early_bird_until, perks"
        )
        .in_("event_id", event_ids)
        .execute()
    )
    return [row for row in (response.data or []) if isinstance(row, dict)]


def _fetch_price_tiers(client: Any, ticket_type_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not ticket_type_ids:
        return {}
    response = (
        client.table("ticket_type_price_tiers")
        .select("ticket_type_id, min_qty, price_ngwee")
        .in_("ticket_type_id", ticket_type_ids)
        .order("min_qty")
        .execute()
    )
    by_type: dict[str, list[dict[str, Any]]] = {}
    for row in response.data or []:
        if isinstance(row, dict) and row.get("ticket_type_id") is not None:
            by_type.setdefault(str(row["ticket_type_id"]), []).append(row)
    return by_type


def _fetch_tickets(client: Any, instance_ids: list[str]) -> list[dict[str, Any]]:
    if not instance_ids:
        return []
    response = (
        client.table("tickets")
        .select("id, instance_id, ticket_type_id, status")
        .in_("instance_id", instance_ids)
        .execute()
    )
    return [row for row in (response.data or []) if isinstance(row, dict)]


def build_browse_response(
    client: Any,
    *,
    date_window: DateWindow | None = None,
    category: EventCategory | None = None,
    ref: datetime | None = None,
    on_date: date | None = None,
    city: str | None = None,
    neighbourhood: str | None = None,
    near_lat: float | None = None,
    near_lng: float | None = None,
    radius_km: float = NEAR_ME_DEFAULT_KM,
    archetype: EventArchetype | None = None,
    price_max_ngwee: int | None = None,
    free_only: bool = False,
) -> EventBrowseResponse:
    now = (ref or datetime.now(LUSAKA_TZ)).astimezone(ZoneInfo("UTC"))
    ref_lusaka = (ref or datetime.now(LUSAKA_TZ)).astimezone(LUSAKA_TZ)
    bounds = window_bounds(date_window, on_date=on_date, ref=ref_lusaka)
    family, parent_slugs = _load_category_taxonomy(client)

    events = _fetch_published_events(client)
    event_ids = [str(row["id"]) for row in events if row.get("id")]
    instances = _fetch_instances(client, event_ids)
    ticket_types = _fetch_ticket_types(client, event_ids)
    instance_ids = [str(row["id"]) for row in instances if row.get("id")]
    tickets = _fetch_tickets(client, instance_ids)

    instances_by_event: dict[str, list[dict[str, Any]]] = {}
    for row in instances:
        event_id = str(row.get("event_id") or "")
        instances_by_event.setdefault(event_id, []).append(row)

    ticket_types_by_event: dict[str, list[dict[str, Any]]] = {}
    for row in ticket_types:
        event_id = str(row.get("event_id") or "")
        ticket_types_by_event.setdefault(event_id, []).append(row)

    tickets_by_instance = _ticket_counts_by_instance(tickets)
    tickets_by_type = _ticket_counts_by_type(tickets)

    items: list[EventBrowseItem] = []
    calendar_date_set: set[date] = set()

    for event in events:
        event_id = str(event["id"])
        event_instances = order_instances(instances_by_event.get(event_id, []))
        event_ticket_types = ticket_types_by_event.get(event_id, [])
        raw_category = event.get("category_slug")
        event_category: str | None = raw_category if isinstance(raw_category, str) else None

        if not _matches_category(
            category,
            ticket_type_rows=event_ticket_types,
            event_category=event_category,
            family=family,
        ):
            continue

        event_archetype, _source = resolve_archetype(
            event.get("archetype"), event_category, str(event.get("event_type") or "")
        )
        if archetype is not None and event_archetype != archetype:
            continue
        if free_only and not _event_is_free(event_ticket_types):
            continue
        if price_max_ngwee is not None:
            lowest = _min_price_ngwee(event_ticket_types)
            if lowest is None or lowest > price_max_ngwee:
                continue

        city_value = event.get("city") if isinstance(event.get("city"), str) else None
        if city and (not city_value or city_value.casefold() != city.casefold()):
            venue = event.get("venue") if isinstance(event.get("venue"), str) else ""
            landmark = event.get("landmark") if isinstance(event.get("landmark"), str) else ""
            haystack = f"{city_value or ''} {venue} {landmark}".casefold()
            if city.casefold() not in haystack:
                continue

        if neighbourhood:
            venue = event.get("venue") if isinstance(event.get("venue"), str) else ""
            landmark = event.get("landmark") if isinstance(event.get("landmark"), str) else ""
            place = f"{landmark} {venue}".casefold()
            if neighbourhood.casefold() not in place:
                continue

        upcoming = _upcoming_instances(event_instances, now=now)
        if not upcoming:
            continue

        matching_instances = upcoming
        if bounds is not None:
            matching_instances = [
                row
                for row in upcoming
                if instance_in_bounds(parse_starts_at(row["starts_at"]), bounds)
            ]
            if not matching_instances:
                continue

        next_instance = matching_instances[0]
        next_starts_at = parse_starts_at(next_instance["starts_at"])
        calendar_date_set.add(next_starts_at.astimezone(LUSAKA_TZ).date())

        spots_sold = tickets_by_instance.get(str(next_instance["id"]), 0)
        spots_total = int(next_instance.get("capacity") or 0)
        vendor_raw = event.get("vendors")
        vendor_row = vendor_raw if isinstance(vendor_raw, dict) else None
        sold_out = _browse_item_sold_out(
            next_instance,
            event_ticket_types,
            tickets_by_instance=tickets_by_instance,
            tickets_by_type=tickets_by_type,
        )
        event_lat = event.get("lat") if isinstance(event.get("lat"), (int, float)) else None
        event_lng = event.get("lng") if isinstance(event.get("lng"), (int, float)) else None
        if not within_near_me_radius(
            event_lat=float(event_lat) if event_lat is not None else None,
            event_lng=float(event_lng) if event_lng is not None else None,
            user_lat=near_lat,
            user_lng=near_lng,
            radius_km=radius_km,
        ):
            continue

        items.append(
            EventBrowseItem(
                id=event_id,
                slug=str(event.get("slug") or ""),
                title=str(event.get("title") or ""),
                venue=event.get("venue") if isinstance(event.get("venue"), str) else None,
                images=_parse_images(event.get("images")),
                category=event_category,
                event_type=normalize_event_type(event.get("event_type")),
                archetype=event_archetype,
                next_starts_at=next_starts_at,
                min_price_ngwee=_min_price_ngwee(event_ticket_types),
                is_free=_event_is_free(event_ticket_types),
                spots_sold=spots_sold,
                spots_total=spots_total,
                is_sold_out=sold_out,
                is_selling_fast=is_selling_fast(
                    spots_sold=spots_sold, spots_total=spots_total, is_sold_out=sold_out
                ),
                city=city_value if isinstance(city_value, str) else None,
                organiser=_parse_organiser(vendor_row),
            )
        )

        for row in matching_instances:
            calendar_date_set.add(parse_starts_at(row["starts_at"]).astimezone(LUSAKA_TZ).date())

    def _rank_key(item: EventBrowseItem) -> tuple[int, int, int, int, float, datetime]:
        organiser = item.organiser
        event_row = next((row for row in events if str(row.get("id")) == item.id), {})
        lat_raw = event_row.get("lat") if isinstance(event_row, dict) else None
        lng_raw = event_row.get("lng") if isinstance(event_row, dict) else None
        return browse_rank_tuple(
            next_starts_at=item.next_starts_at or datetime.max.replace(tzinfo=ZoneInfo("UTC")),
            spots_sold=item.spots_sold,
            spots_total=item.spots_total,
            is_sold_out=item.is_sold_out,
            verified=bool(organiser.preferred_badge),
            event_lat=float(lat_raw) if isinstance(lat_raw, (int, float)) else None,
            event_lng=float(lng_raw) if isinstance(lng_raw, (int, float)) else None,
            user_lat=near_lat,
            user_lng=near_lng,
            category=item.category,
            affinity_categories=frozenset(),
        )

    items.sort(key=_rank_key)
    calendar_dates = sorted(day.isoformat() for day in calendar_date_set)

    return EventBrowseResponse(
        items=items,
        total=len(items),
        calendar_dates=calendar_dates,
        categories=parent_slugs,
    )


def _load_access_credential(client: Any, event_id: str) -> tuple[str, int] | None:
    response = (
        client.table("event_access_credentials")
        .select("code_hash, version")
        .eq("event_id", event_id)
        .maybe_single()
        .execute()
    )
    row = getattr(response, "data", None)
    if not isinstance(row, dict) or not isinstance(row.get("code_hash"), str):
        return None
    try:
        version = int(row.get("version") or 0)
    except (TypeError, ValueError):
        return None
    return row["code_hash"], version if version > 0 else 1


def _require_private_access(client: Any, *, event_id: str, access_proof: str | None) -> None:
    credential = _load_access_credential(client, event_id)
    if (
        credential is None
        or verify_event_access_proof(
            access_proof,
            event_id=event_id,
            credential_version=credential[1],
        )
        is None
    ):
        # Keep private-event existence non-disclosing.
        raise AppError("event.not_found", "Event not found", 404)


def _rate_limit_access_unlock(request: Request, client: Any) -> None:
    allowed, retry_after = bump_rate_counter(
        scope="event_access_unlock_ip",
        key=get_client_ip(request),
        window=timedelta(minutes=1),
        limit=5,
        client=client,
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="events.access.errors.rateLimited",
            message="Too many event access attempts",
        )


def _fetch_co_host(client: Any, event_id: str) -> EventCoHostResponse | None:
    """Co-host vendor of a published collaboration event, best effort (display only)."""
    try:
        split = (
            client.table("event_revenue_splits")
            .select("co_host_vendor_id")
            .eq("event_id", event_id)
            .maybe_single()
            .execute()
        )
        split_row = getattr(split, "data", None)
        if not isinstance(split_row, dict) or not isinstance(
            split_row.get("co_host_vendor_id"), str
        ):
            return None
        vendor = (
            client.table("vendors")
            .select("slug, display_name, logo_url, status")
            .eq("id", split_row["co_host_vendor_id"])
            .maybe_single()
            .execute()
        )
        row = getattr(vendor, "data", None)
        if (
            not isinstance(row, dict)
            or row.get("status") != "active"
            or not isinstance(row.get("slug"), str)
            or not isinstance(row.get("display_name"), str)
        ):
            return None
        logo = row.get("logo_url")
        return EventCoHostResponse(
            slug=row["slug"],
            display_name=row["display_name"],
            logo_url=logo if isinstance(logo, str) else None,
        )
    except Exception:
        return None


def build_detail_response(
    client: Any, slug: str, *, access_proof: str | None = None
) -> EventDetailResponse:
    event = _fetch_event_by_slug(client, slug)
    if event is None:
        raise AppError("event.not_found", "Event not found", 404)

    # Detail accepts the short-lived signed proof only; a code is exchanged on
    # a dedicated POST so plaintext never travels in URLs or calendar links.
    if str(event.get("visibility") or "public") == "private":
        _require_private_access(client, event_id=str(event["id"]), access_proof=access_proof)

    event_id = str(event["id"])
    instances = order_instances(_fetch_instances(client, [event_id]))
    ticket_types = _fetch_ticket_types(client, [event_id])
    tiers_by_type = _fetch_price_tiers(
        client, [str(row["id"]) for row in ticket_types if row.get("id")]
    )
    tickets = _fetch_tickets(client, [str(row["id"]) for row in instances if row.get("id")])

    tickets_by_instance = _ticket_counts_by_instance(tickets)
    tickets_by_type = _ticket_counts_by_type(tickets)

    vendor_raw = event.get("vendors")
    vendor_row = vendor_raw if isinstance(vendor_raw, dict) else None
    if vendor_row is not None:
        vendor_row = without_private_numbers(client, [vendor_row])[0]
    organiser = _parse_organiser(vendor_row)
    # Prefer the event's own landmark (0036 column); fall back to the organiser's
    # vendor-location landmark.
    event_landmark = event.get("landmark")
    landmark = (
        event_landmark.strip()
        if isinstance(event_landmark, str) and event_landmark.strip()
        else organiser.landmark
    )
    raw_category = event.get("category_slug")
    category = raw_category if isinstance(raw_category, str) else None

    instance_responses = [
        _build_instance_response(row, spots_sold=tickets_by_instance.get(str(row["id"]), 0))
        for row in instances
    ]
    ticket_type_responses = [
        _build_ticket_type_response(
            row,
            tickets_sold=tickets_by_type.get(str(row["id"]), 0),
            tiers=tiers_by_type.get(str(row["id"]), []),
        )
        for row in ticket_types
    ]

    now = datetime.now(ZoneInfo("UTC"))
    age_restriction = event.get("age_restriction")
    archetype, _source = resolve_archetype(
        event.get("archetype"), category, str(event.get("event_type") or "")
    )
    return EventDetailResponse(
        id=event_id,
        slug=str(event.get("slug") or ""),
        title=str(event.get("title") or ""),
        description=event.get("description") if isinstance(event.get("description"), str) else None,
        venue=event.get("venue") if isinstance(event.get("venue"), str) else None,
        lat=float(event["lat"]) if event.get("lat") is not None else None,
        lng=float(event["lng"]) if event.get("lng") is not None else None,
        landmark=landmark,
        images=_parse_images(event.get("images")),
        category=category,
        event_type=normalize_event_type(event.get("event_type")),
        archetype=archetype,
        archetype_details=public_details(archetype, event.get("archetype_details")),
        visibility=normalize_visibility(
            event.get("visibility") if isinstance(event.get("visibility"), str) else None
        ),
        age_restriction=int(age_restriction) if age_restriction is not None else None,
        platform_fee_payer="buyer" if event.get("platform_fee_payer") == "buyer" else "organiser",
        platform_fee_bps=EVENT_TICKETS_RATE_BPS,
        id_check_enabled=bool(event.get("id_check_enabled")),
        instances=instance_responses,
        ticket_types=ticket_type_responses,
        min_price_ngwee=_min_price_ngwee(ticket_types),
        is_free=_event_is_free(ticket_types),
        is_sold_out=_event_sold_out(
            instances,
            ticket_types,
            tickets_by_instance=tickets_by_instance,
            tickets_by_type=tickets_by_type,
            only_upcoming=True,
            now=now,
        ),
        organiser=organiser,
        co_host=_fetch_co_host(client, event_id),
        refund_policy_key=event.get("refund_policy_key")
        if isinstance(event.get("refund_policy_key"), str)
        and str(event.get("refund_policy_key")).strip()
        else None,
    )


@router.get("", response_model=EventBrowseResponse)
def list_events(
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
    date_window: Annotated[DateWindow | None, Query(alias="date_window")] = None,
    category: Annotated[EventCategory | None, Query()] = None,
    on_date: Annotated[date | None, Query(alias="on_date")] = None,
    city: Annotated[str | None, Query(max_length=80)] = None,
    neighbourhood: Annotated[str | None, Query(max_length=80)] = None,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    radius_km: Annotated[float, Query(gt=0, le=200)] = NEAR_ME_DEFAULT_KM,
    sort: Annotated[EventSort, Query()] = "soonest",
    archetype: Annotated[EventArchetype | None, Query()] = None,
    price_max: Annotated[int | None, Query(ge=0, le=1_000_000_000)] = None,
    free: Annotated[bool, Query()] = False,
) -> EventBrowseResponse:
    response = build_browse_response(
        supabase.client,
        date_window=date_window,
        category=category,
        on_date=on_date,
        city=city.strip() if city else None,
        neighbourhood=neighbourhood.strip() if neighbourhood else None,
        near_lat=lat,
        near_lng=lng,
        radius_km=radius_km,
        archetype=archetype,
        price_max_ngwee=price_max,
        free_only=free,
    )
    return response.model_copy(update={"items": sort_events(response.items, sort)})


@router.post("/{slug}/access/unlock", response_model=EventAccessUnlockResponse)
def unlock_private_event_access(
    slug: str,
    body: EventAccessUnlockRequest,
    request: Request,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
) -> EventAccessUnlockResponse:
    _rate_limit_access_unlock(request, supabase.client)
    event = _fetch_event_by_slug(supabase.client, slug)
    if event is None or str(event.get("visibility") or "public") != "private":
        raise AppError("event.not_found", "Event not found", 404)
    event_id = str(event["id"])
    credential = _load_access_credential(supabase.client, event_id)
    if credential is None or not verify_access_code(body.code, credential[0]):
        raise AppError("event.not_found", "Event not found", 404)
    proof = issue_event_access_proof(event_id=event_id, credential_version=credential[1])
    verified = verify_event_access_proof(
        proof,
        event_id=event_id,
        credential_version=credential[1],
    )
    if verified is None:  # pragma: no cover - signing invariant
        raise RuntimeError("new private-event access proof did not verify")
    return EventAccessUnlockResponse(access_proof=proof, expires_at=verified.expires_at)


@router.get("/{slug}", response_model=EventDetailResponse)
def get_event(
    slug: str,
    supabase: Annotated[_ServiceClient, Depends(get_supabase_client)],
    access_proof: Annotated[str | None, Header(alias="X-Event-Access")] = None,
) -> EventDetailResponse:
    return build_detail_response(supabase.client, slug, access_proof=access_proof)
