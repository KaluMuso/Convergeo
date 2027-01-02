from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace
from typing import Annotated, Any, Literal

import jwt
from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit import bump_rate_counter, raise_rate_limited
from app.core.ratelimit_policies import enforce_registered_policy
from app.core.supabase import get_user_client
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import StrictModel
from app.schemas.cart_tickets import TicketLineOut, ticket_line_out
from app.services.cart.events import emit_cart_add
from app.services.cart.grouping import (
    CartLineView,
    group_by_vendor,
    line_variant_id,
    line_variant_options,
    listing_display_title,
)
from app.services.cart.line_images import lookup_cart_line_images
from app.services.cart.merge import (
    MergeConflict,
    MergeResolution,
    merge_cart_items,
    validate_item_qty_for_listing,
)
from app.services.cart.read_path import prepare_cart_items_for_read
from app.services.cart.store import (
    create_guest_cart,
    fetch_active_cart_by_guest,
    fetch_listing,
    fetch_listings_for_items,
    get_service_client,
    service_db_client,
)
from app.services.cart.tickets import (
    TicketCartLine,
    load_cart_ticket_lines,
    ticket_platform_fee_ngwee,
    ticket_subtotal_ngwee,
)
from app.services.cart.totals import cart_subtotal_ngwee, line_total_ngwee
from app.services.clips.attribution import validate_clip_attribution
from app.services.inventory.location_stock import resolve_stock_location_id
from app.services.listings.class_rules import (
    count_listing_images,
    count_weekly_committed_qty,
    listing_lead_time_days,
    validate_listing_purchasable_for_cart,
)
from app.services.listings.variants import (
    EMPTY_SET,
    ListingVariant,
    ListingVariantSet,
    load_variant_sets,
    overlay_listing_for_variant,
    resolve_variant_for_purchase,
)
from app.services.offers.apply import OfferPricing, price_line_views, price_unified
from app.services.payments.gate import payments_enabled
from app.services.pilot_hide import WISHLIST_FLAG, require_pilot_hide
from app.services.stock.revalidate import CartLineSnapshot, revalidate_lines
from app.services.wholesale.access import wholesale_pricing_eligible
from app.settings import Settings, get_settings
from fastapi import APIRouter, Depends, Request, Response
from jwt.exceptions import InvalidTokenError
from postgrest.exceptions import APIError
from pydantic import BaseModel, Field
from supabase import Client

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/cart",
    tags=["cart"],
    dependencies=[Depends(enforce_registered_policy)],
)
GUEST_CART_COOKIE = "vergeo_guest_cart"
GUEST_CART_MAX_AGE_SECONDS = 60 * 60 * 24 * 30
_CART_ADD_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


@dataclass(frozen=True, slots=True)
class CartOwner:
    cart_id: str | None
    user_id: str | None
    guest_token: str | None
    is_guest: bool


class CartItemInput(BaseModel):
    listing_id: str
    qty: int = Field(ge=1)
    pickup_location_id: str | None = None
    fulfilment: Literal["pickup", "delivery"] | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    #: M17-P05 attribution. A CLAIM, not a credit: validated server-side against
    #: a published clip that actually links this listing, and silently dropped
    #: otherwise. Refusing the cart action on a bad clip id would let a forged
    #: value DENY someone their add-to-cart, which is the worse bug.
    clip_id: str | None = None
    #: Required when the listing has option groups (colour/size). Validated
    #: server-side: must be an ACTIVE variant of THIS listing with enough stock.
    listing_variant_id: str | None = None


class CartItemUpdate(BaseModel):
    qty: int = Field(ge=1)
    pickup_location_id: str | None = None
    fulfilment: Literal["pickup", "delivery"] | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class AcceptRfqCartRequest(BaseModel):
    qty: int = Field(default=1, ge=1)
    #: The price on the customer's screen. Optional only so that a website from before this
    #: field keeps working while a release rolls out.
    expected_price_ngwee: int | None = Field(default=None, gt=0, strict=True)
    pickup_location_id: str | None = None
    fulfilment: Literal["pickup", "delivery"] | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None


class VariantOptionResponse(BaseModel):
    group: str
    value: str


class CartLineResponse(BaseModel):
    id: str
    listing_id: str
    vendor_id: str
    qty: int
    unit_price_ngwee: int
    wholesale: bool
    line_total_ngwee: int
    title_override: str | None = None
    product_class: str = "A"
    condition: str = "new"
    sale_unit: str = "each"
    unit_step_milli: int = 1000
    min_steps: int = 1
    fulfilment_mode: str = "stocked"
    lead_time_days: int | None = None
    vendor_capacity_per_week: int | None = None
    defect_notes: str | None = None
    is_rfq_quote: bool = False
    listing_variant_id: str | None = None
    variant_options: list[VariantOptionResponse] = Field(default_factory=list)
    #: W8 offers — list total before the offer (None when no offer priced the line).
    list_line_total_ngwee: int | None = None
    offer_id: str | None = None
    #: Cloudinary public id of the line's thumbnail; None shows the placeholder.
    image_public_id: str | None = None


class OfferGiftResponse(BaseModel):
    offer_id: str
    listing_id: str
    qty: int
    title: str | None = None
    reference_unit_price_ngwee: int


class AppliedOfferResponse(BaseModel):
    offer_id: str
    offer_type: str
    title: str
    vendor_id: str
    discount_ngwee: int
    gift_qty: int
    applications: int


class VendorGroupResponse(BaseModel):
    vendor_id: str
    #: Shop display name; ``None`` when it cannot be read (the app then shows a
    #: neutral label, never the raw vendor id).
    vendor_name: str | None = None
    items: list[CartLineResponse]
    subtotal_ngwee: int
    delivery_eligible: bool
    gifts: list[OfferGiftResponse] = Field(default_factory=list)
    savings_ngwee: int = 0


class MergeConflictResponse(BaseModel):
    listing_id: str
    code: str
    message_key: str
    details: dict[str, Any]


class ChangeNoticeResponse(BaseModel):
    listing_id: str
    kind: str
    requested_qty: int
    available_qty: int | None = None
    snapshot_price_ngwee: int
    current_price_ngwee: int | None = None


class CartResponse(BaseModel):
    cart_id: str
    items: list[CartLineResponse]
    vendor_groups: list[VendorGroupResponse]
    #: Products + event tickets (after offers).
    subtotal_ngwee: int
    #: Unified cart: event-ticket lines (signed-in buyers only), priced live.
    ticket_lines: list[TicketLineOut] = Field(default_factory=list)
    #: Ticket lines that can no longer be bought (event unpublished, etc.).
    unavailable_ticket_line_ids: list[str] = Field(default_factory=list)
    #: Buyer-paid ticket platform fee, added at checkout.
    platform_fee_ngwee: int = 0
    #: False when the cart holds event tickets (prepaid only).
    cod_allowed: bool = True
    #: False while the online-payment kill switch is off (pilot: cash on delivery only), so the
    #: cart can hide the held-payment (escrow) explainer that only applies to prepaid orders.
    online_payments_open: bool = True
    conflicts: list[MergeConflictResponse] = Field(default_factory=list)
    notices: list[ChangeNoticeResponse] = Field(default_factory=list)
    savings_ngwee: int = 0
    offers: list[AppliedOfferResponse] = Field(default_factory=list)


class RevalidateResponse(BaseModel):
    notices: list[ChangeNoticeResponse]
    has_changes: bool


class SaveForLaterResponse(BaseModel):
    listing_id: str
    product_id: str | None = None
    product_slug: str | None = None
    removed: bool
    cart: CartResponse


class CartMergeResolutionInput(BaseModel):
    accept_price_changes: list[str] = Field(default_factory=list)
    accepted_price_proposals: dict[str, str] = Field(default_factory=dict)
    pickup_location_choices: dict[str, str | None] = Field(default_factory=dict)
    remove_listing_ids: list[str] = Field(default_factory=list)


def _sign_guest_cart_cookie(guest_token: str, settings: Settings) -> str:
    return jwt.encode(
        {"gt": guest_token, "typ": "cart_guest"},
        settings.supabase_service_role_key,
        algorithm="HS256",
    )


def _verify_guest_cart_cookie(cookie_value: str, settings: Settings) -> str:
    try:
        payload = jwt.decode(
            cookie_value,
            settings.supabase_service_role_key,
            algorithms=["HS256"],
        )
    except InvalidTokenError as exc:
        raise AppError(
            code="cart.invalid_guest_token",
            message="Guest cart token is invalid or expired",
            http_status=401,
            details={"retry": False},
        ) from exc

    guest_token = payload.get("gt")
    if not isinstance(guest_token, str) or not guest_token.strip():
        raise AppError(
            code="cart.invalid_guest_token",
            message="Guest cart token is invalid or expired",
            http_status=401,
            details={"retry": False},
        )
    return guest_token.strip()


def _new_guest_token() -> str:
    return secrets.token_urlsafe(32)


def _set_guest_cookie(response: Response, guest_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=GUEST_CART_COOKIE,
        value=_sign_guest_cart_cookie(guest_token, settings),
        httponly=True,
        secure=settings.env != "development",
        samesite="lax",
        max_age=GUEST_CART_MAX_AGE_SECONDS,
        path="/",
    )


def _clear_guest_cookie(response: Response) -> None:
    response.delete_cookie(key=GUEST_CART_COOKIE, path="/")


async def _optional_current_user(request: Request) -> CurrentUser | None:
    authorization = request.headers.get("Authorization")
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return await get_current_user(request, get_settings())


def _business_eligible_for_user(user_id: str | None) -> bool:
    """Wholesale/tier pricing applies only with the ``wholesale_buyer`` flag ON and
    a verified business buyer (``app.services.wholesale.access``). Flag OFF keeps
    the founder rule: every cart line is retail and wholesale listings are
    rejected. Kept as one seam so no cart path can drift back to a status lookup."""
    if not user_id:
        return False
    try:
        service = get_service_client()
    except Exception:
        return False
    return wholesale_pricing_eligible(service, user_id)


def _resolve_guest_token(request: Request, settings: Settings) -> str | None:
    cookie = request.cookies.get(GUEST_CART_COOKIE)
    if not cookie:
        return None
    return _verify_guest_cart_cookie(cookie, settings)


def _extract_bearer_token(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        token = auth.removeprefix("Bearer ").strip()
        return token or None
    return None


def _fetch_active_cart_by_user(client: Client, user_id: str) -> dict[str, Any] | None:
    response = (
        client.table("carts")
        .select("id, user_id, guest_token, status")
        .eq("user_id", user_id)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    rows = response.data
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0]
    return None


def _create_user_cart(client: Client, user_id: str) -> dict[str, Any]:
    cart_id = str(uuid.uuid4())
    response = (
        client.table("carts")
        .insert({"id": cart_id, "user_id": user_id, "status": "active"})
        .execute()
    )
    rows = response.data
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0]
    return {"id": cart_id, "user_id": user_id, "guest_token": None, "status": "active"}


async def _resolve_cart_owner(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> CartOwner:
    current_user = await _optional_current_user(request)
    if current_user is not None:
        client = get_user_client(current_user.token, settings)
        cart = _fetch_active_cart_by_user(client, current_user.id)
        if cart is None:
            cart = _create_user_cart(client, current_user.id)
        return CartOwner(
            cart_id=str(cart["id"]),
            user_id=current_user.id,
            guest_token=None,
            is_guest=False,
        )

    guest_token = _resolve_guest_token(request, settings)
    if guest_token is None:
        guest_token = _new_guest_token()
        _set_guest_cookie(response, guest_token, settings)
        cart = create_guest_cart(guest_token)
        return CartOwner(
            cart_id=str(cart["id"]),
            user_id=None,
            guest_token=guest_token,
            is_guest=True,
        )

    cart = fetch_active_cart_by_guest(guest_token)
    if cart is None:
        cart = create_guest_cart(guest_token)
    return CartOwner(
        cart_id=str(cart["id"]),
        user_id=None,
        guest_token=guest_token,
        is_guest=True,
    )


#: ``cart_id`` returned for a visitor who has no guest cart yet. The client only
#: requires a non-empty string; the first add mints the real cart and cookie.
UNMINTED_GUEST_CART_ID = "guest-unminted"


async def _resolve_cart_owner_for_read(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> CartOwner:
    """Resolve the owner for a read without minting a guest cart.

    A cookieless visitor's page-load cart read used to mint a cart row and a
    Set-Cookie. A first add racing that read minted a second cart, and the cookie
    could end up pointing at the empty one, so the add vanished. Reads now leave
    cookieless visitors alone; only a mutation mints.
    """
    if (
        not request.headers.get("Authorization", "").startswith("Bearer ")
        and _resolve_guest_token(request, settings) is None
    ):
        return CartOwner(cart_id=None, user_id=None, guest_token=None, is_guest=True)
    return await _resolve_cart_owner(request, response, settings)


def _db_client_for_owner(
    owner: CartOwner,
    *,
    settings: Settings,
    user_token: str | None,
) -> Client:
    if owner.is_guest:
        return service_db_client()
    if user_token is None:
        raise AppError(code="unauthorized", message="Authentication required", http_status=401)
    return get_user_client(user_token, settings)


def _fetch_cart_items(client: Client, cart_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("cart_items")
        .select(
            "id, cart_id, listing_id, qty, unit_price_ngwee, wholesale, "
            "pickup_location_id, rfq_thread_id, listing_variant_id"
        )
        .eq("cart_id", cart_id)
        .execute()
    )
    rows = response.data
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _cart_response(
    *,
    cart_id: str,
    items: list[dict[str, Any]],
    listings_by_id: dict[str, dict[str, Any]],
    business_eligible: bool,
    conflicts: list[MergeConflict] | None = None,
    customer_id: str | None = None,
) -> CartResponse:
    """Build a cart response after read-path access filtering and price derivation."""
    rfq_threads_by_id: dict[str, dict[str, Any]] | None = None
    if customer_id is not None:
        from app.services.rfq.listing_cart_authority import fetch_rfq_threads_for_items

        rfq_threads_by_id = fetch_rfq_threads_for_items(service_db_client(), items)
    prepared = prepare_cart_items_for_read(
        items,
        listings_by_id,
        business_eligible=business_eligible,
        customer_id=customer_id,
        rfq_threads_by_id=rfq_threads_by_id,
    )
    merged_conflicts = list(conflicts or []) + prepared.conflicts
    return _build_cart_response(
        cart_id=cart_id,
        items=prepared.items,
        listings_by_id=listings_by_id,
        conflicts=merged_conflicts or None,
        customer_id=customer_id,
    )


def _vendor_display_names(vendor_ids: list[str]) -> dict[str, str]:
    """Shop names for the cart's vendor groups; never fails the cart read."""
    ids = sorted({vendor_id for vendor_id in vendor_ids if vendor_id})
    if not ids:
        return {}
    try:
        response = (
            service_db_client().table("vendors").select("id, display_name").in_("id", ids).execute()
        )
    except Exception:
        logger.warning("cart.vendor_names_failed", exc_info=True)
        return {}
    rows = response.data if isinstance(response.data, list) else []
    return {
        str(row["id"]): str(row["display_name"]).strip()
        for row in rows
        if isinstance(row, dict) and row.get("id") and str(row.get("display_name") or "").strip()
    }


def _price_cart_offers(
    line_views: list[CartLineView], customer_id: str | None
) -> tuple[list[CartLineView], OfferPricing | None]:
    """W8: apply live offers to the cart view; never fails the cart read."""
    try:
        return price_line_views(line_views, service_db_client(), customer_id=customer_id)
    except Exception:
        logger.warning("cart.offer_pricing_failed", exc_info=True)
        return line_views, None


def _load_ticket_lines_for_read(cart_id: str, customer_id: str | None) -> list[TicketCartLine]:
    """Unified cart: a signed-in buyer's ticket lines; never fails the cart read."""
    if customer_id is None or not cart_id:
        return []
    try:
        return load_cart_ticket_lines(cart_id, client=service_db_client())
    except Exception:
        logger.warning("cart.ticket_lines_read_failed", exc_info=True)
        return []


def _price_cart_with_tickets(
    line_views: list[CartLineView],
    ticket_lines: list[TicketCartLine],
    customer_id: str | None,
) -> tuple[list[CartLineView], list[TicketCartLine], OfferPricing | None]:
    if not ticket_lines:
        views, pricing = _price_cart_offers(line_views, customer_id)
        return views, ticket_lines, pricing
    try:
        return price_unified(line_views, ticket_lines, service_db_client(), customer_id=customer_id)
    except Exception:
        logger.warning("cart.offer_pricing_failed", exc_info=True)
        return line_views, ticket_lines, None


def _build_cart_response(
    *,
    cart_id: str,
    items: list[dict[str, Any]],
    listings_by_id: dict[str, dict[str, Any]],
    conflicts: list[MergeConflict] | None = None,
    customer_id: str | None = None,
) -> CartResponse:
    line_views: list[CartLineView] = []
    for item in items:
        listing_id = str(item["listing_id"])
        listing = listings_by_id.get(listing_id, {})
        qty = int(item["qty"])
        unit_price = int(item["unit_price_ngwee"])
        from app.services.rfq.listing_cart_authority import is_rfq_pinned_line

        is_rfq_quote = is_rfq_pinned_line(item)
        line_views.append(
            CartLineView(
                id=str(item["id"]),
                listing_id=listing_id,
                vendor_id=str(listing.get("vendor_id", "")),
                qty=qty,
                unit_price_ngwee=unit_price,
                wholesale=bool(item.get("wholesale", False)),
                line_total_ngwee=line_total_ngwee(qty, unit_price),
                title_override=listing_display_title(listing),
                product_class=str(listing.get("product_class") or "A"),
                condition=str(listing.get("condition") or "new"),
                sale_unit=str(listing.get("sale_unit") or "each"),
                unit_step_milli=int(listing.get("unit_step_milli") or 1000),
                min_steps=int(listing.get("min_steps") or 1),
                fulfilment_mode=str(listing.get("fulfilment_mode") or "stocked"),
                lead_time_days=listing_lead_time_days(listing),
                vendor_capacity_per_week=(
                    int(listing["vendor_capacity_per_week"])
                    if listing.get("vendor_capacity_per_week") is not None
                    else None
                ),
                defect_notes=(
                    str(listing["defect_notes"]) if listing.get("defect_notes") else None
                ),
                is_rfq_quote=is_rfq_quote,
                listing_variant_id=line_variant_id(item),
                variant_options=line_variant_options(listing),
            )
        )

    ticket_lines = _load_ticket_lines_for_read(cart_id, customer_id)
    line_views, ticket_lines, offer_pricing = _price_cart_with_tickets(
        line_views, ticket_lines, customer_id
    )
    vendor_groups = group_by_vendor(line_views)
    vendor_names = _vendor_display_names([group.vendor_id for group in vendor_groups])
    line_images = lookup_cart_line_images([line.listing_id for line in line_views])
    subtotal = (
        sum(line.line_total_ngwee for line in line_views)
        if offer_pricing is not None
        else cart_subtotal_ngwee([(line.qty, line.unit_price_ngwee) for line in line_views])
    )
    purchasable_tickets = [line for line in ticket_lines if line.available]
    subtotal += ticket_subtotal_ngwee(purchasable_tickets)

    return CartResponse(
        cart_id=cart_id,
        items=[
            CartLineResponse(
                id=line.id,
                listing_id=line.listing_id,
                vendor_id=line.vendor_id,
                qty=line.qty,
                unit_price_ngwee=line.unit_price_ngwee,
                wholesale=line.wholesale,
                line_total_ngwee=line.line_total_ngwee,
                title_override=line.title_override,
                product_class=line.product_class,
                condition=line.condition,
                sale_unit=line.sale_unit,
                unit_step_milli=line.unit_step_milli,
                min_steps=line.min_steps,
                fulfilment_mode=line.fulfilment_mode,
                lead_time_days=line.lead_time_days,
                vendor_capacity_per_week=line.vendor_capacity_per_week,
                defect_notes=line.defect_notes,
                is_rfq_quote=line.is_rfq_quote,
                listing_variant_id=line.listing_variant_id,
                variant_options=_variant_option_responses(line),
                list_line_total_ngwee=line.list_line_total_ngwee,
                offer_id=line.offer_id,
                image_public_id=line_images.get(line.listing_id),
            )
            for line in line_views
        ],
        vendor_groups=[
            VendorGroupResponse(
                vendor_id=group.vendor_id,
                vendor_name=vendor_names.get(group.vendor_id),
                items=[
                    CartLineResponse(
                        id=item.id,
                        listing_id=item.listing_id,
                        vendor_id=item.vendor_id,
                        qty=item.qty,
                        unit_price_ngwee=item.unit_price_ngwee,
                        wholesale=item.wholesale,
                        line_total_ngwee=item.line_total_ngwee,
                        title_override=item.title_override,
                        product_class=item.product_class,
                        condition=item.condition,
                        sale_unit=item.sale_unit,
                        unit_step_milli=item.unit_step_milli,
                        min_steps=item.min_steps,
                        fulfilment_mode=item.fulfilment_mode,
                        lead_time_days=item.lead_time_days,
                        vendor_capacity_per_week=item.vendor_capacity_per_week,
                        defect_notes=item.defect_notes,
                        is_rfq_quote=item.is_rfq_quote,
                        listing_variant_id=item.listing_variant_id,
                        variant_options=_variant_option_responses(item),
                        list_line_total_ngwee=item.list_line_total_ngwee,
                        offer_id=item.offer_id,
                        image_public_id=line_images.get(item.listing_id),
                    )
                    for item in group.items
                ],
                subtotal_ngwee=group.subtotal_ngwee,
                delivery_eligible=group.delivery_eligible,
                gifts=[
                    OfferGiftResponse(
                        offer_id=gift.offer_id,
                        listing_id=gift.listing_id,
                        qty=gift.qty,
                        title=gift.title,
                        reference_unit_price_ngwee=gift.reference_unit_price_ngwee,
                    )
                    for gift in (
                        offer_pricing.gifts_for_vendor(group.vendor_id) if offer_pricing else []
                    )
                ],
                savings_ngwee=sum(
                    (item.list_line_total_ngwee or item.line_total_ngwee) - item.line_total_ngwee
                    for item in group.items
                ),
            )
            for group in vendor_groups
        ],
        subtotal_ngwee=subtotal,
        ticket_lines=[ticket_line_out(line) for line in ticket_lines],
        unavailable_ticket_line_ids=[line.id for line in ticket_lines if not line.available],
        platform_fee_ngwee=ticket_platform_fee_ngwee(purchasable_tickets),
        cod_allowed=not ticket_lines,
        online_payments_open=payments_enabled(),
        savings_ngwee=offer_pricing.priced.savings_ngwee if offer_pricing else 0,
        offers=[
            AppliedOfferResponse(
                offer_id=application.offer_id,
                offer_type=application.offer_type,
                title=application.title,
                vendor_id=application.vendor_id,
                discount_ngwee=application.discount_ngwee,
                gift_qty=application.gift_qty,
                applications=application.applications,
            )
            for application in (offer_pricing.priced.applications if offer_pricing else ())
        ],
        conflicts=[
            MergeConflictResponse(
                listing_id=conflict.listing_id,
                code=conflict.code,
                message_key=conflict.message_key,
                details=conflict.details,
            )
            for conflict in (conflicts or [])
        ],
    )


def _variant_option_responses(line: CartLineView) -> list[VariantOptionResponse]:
    return [
        VariantOptionResponse(group=group, value=value) for group, value in line.variant_options
    ]


def _variant_set_for(listing_id: str) -> ListingVariantSet:
    return load_variant_sets(service_db_client(), [listing_id]).get(listing_id, EMPTY_SET)


def _variant_conflict_error(
    listing_id: str,
    *,
    existing_variant_id: str | None,
    variant_set: ListingVariantSet,
) -> AppError:
    existing = variant_set.get(existing_variant_id)
    return AppError(
        code="cart.variant_conflict",
        message="Your cart already holds this item in a different option",
        http_status=409,
        details={
            "listing_id": listing_id,
            "existing_listing_variant_id": existing_variant_id,
            "existing_options": variant_set.options_for(existing) if existing else [],
            "message_key": "cart.variant_conflict",
            "retry": False,
        },
    )


def _resolve_line_location_id(
    listing_id: str,
    *,
    pickup_location_id: str | None,
    fulfilment: Literal["pickup", "delivery"] | None,
    delivery_lat: float | None,
    delivery_lng: float | None,
    existing_location_id: str | None = None,
) -> str | None:
    if pickup_location_id is not None:
        return resolve_stock_location_id(
            listing_id,
            pickup_location_id=pickup_location_id,
        )
    if fulfilment == "delivery" and delivery_lat is not None and delivery_lng is not None:
        return resolve_stock_location_id(
            listing_id,
            fulfilment="delivery",
            delivery_lat=delivery_lat,
            delivery_lng=delivery_lng,
        )
    if existing_location_id is not None:
        return resolve_stock_location_id(
            listing_id,
            pickup_location_id=existing_location_id,
        )
    return resolve_stock_location_id(listing_id)


def _enforce_listing_cart_rules(
    listing: dict[str, Any],
    qty: int,
    *,
    location_id: str | None = None,
) -> None:
    service = service_db_client()
    listing_id = str(listing["id"])
    product_class = str(listing.get("product_class") or "A")
    release_flags = {
        "C": ("product_class_c_customer_release",),
        "D": (
            "product_class_d_customer_release",
            "product_class_d_operations_approved",
        ),
        "E": ("product_class_e_customer_release",),
    }
    customer_released = True
    for flag in release_flags.get(product_class, ()):
        response = (
            service.table("feature_flags")
            .select("enabled")
            .eq("flag", flag)
            .maybe_single()
            .execute()
        )
        row = response.data if response is not None and isinstance(response.data, dict) else None
        # A missing flag must not make a pre-release product class purchasable.
        if row is None or row.get("enabled") is not True:
            customer_released = False
            break
    evidence_count = count_listing_images(service, listing_id)
    weekly_committed = count_weekly_committed_qty(service, listing_id)
    validate_listing_purchasable_for_cart(
        listing=listing,
        qty=qty,
        evidence_image_count=evidence_count,
        weekly_committed_qty=weekly_committed,
        location_id=location_id,
        customer_released=customer_released,
    )


@router.get("", response_model=CartResponse)
def get_cart(
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner_for_read)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> CartResponse:
    if owner.cart_id is None:
        return _build_cart_response(
            cart_id=UNMINTED_GUEST_CART_ID,
            items=[],
            listings_by_id={},
            conflicts=None,
            customer_id=None,
        )
    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""
    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    return _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=_business_eligible_for_user(owner.user_id),
        customer_id=owner.user_id,
    )


def _committed_cart_add_replay(
    writer: Any, cart_id: str, key: str, request_body: dict[str, Any]
) -> bool:
    """Check a committed claim, including after validation or a stale snapshot."""
    prior = (
        writer.table("cart_add_requests")
        .select("request_body")
        .eq("cart_id", cart_id)
        .eq("idempotency_key", key)
        .limit(1)
        .execute()
    )
    prior_rows = prior.data if isinstance(prior.data, list) else []
    if prior_rows and isinstance(prior_rows[0], dict):
        if prior_rows[0].get("request_body") != request_body:
            raise AppError(
                code="cart.idempotency_mismatch",
                message="Idempotency key was already used for a different cart add",
                http_status=409,
            )
        return True
    return False


def _keyed_add_result(
    *,
    body: CartItemInput,
    key: str,
    owner: CartOwner,
    client: Client,
    business_eligible: bool,
) -> bool:
    """Apply a keyed add atomically. Return whether this call committed the add."""
    cart_id = owner.cart_id or ""
    request_body = body.model_dump(mode="json")
    try:
        # PostgreSQL canonicalizes UUID arguments. Match its canonical listing
        # identity in the request fingerprint, including uppercase UUID input.
        request_body["listing_id"] = str(uuid.UUID(body.listing_id))
    except ValueError:
        # Preserve the existing listing-validation path for other identifiers.
        pass
    if body.listing_variant_id is not None:
        try:
            request_body["listing_variant_id"] = str(uuid.UUID(body.listing_variant_id))
        except ValueError as exc:
            raise AppError(
                code="cart.variant_invalid",
                message="That option does not belong to this item",
                http_status=422,
                details={
                    "listing_id": body.listing_id,
                    "listing_variant_id": body.listing_variant_id,
                    "message_key": "cart.variant_invalid",
                },
            ) from exc
    writer = service_db_client()
    variant_set = _variant_set_for(body.listing_id)
    # A completed retry must still succeed if the listing or stock changed in
    # the meantime. The RPC repeats this check under a cart row lock for races.
    if _committed_cart_add_replay(writer, cart_id, key, request_body):
        return False

    for _ in range(5):
        if _committed_cart_add_replay(writer, cart_id, key, request_body):
            return False
        try:
            # A stale line may coincide with a price or availability change.
            raw_listing = fetch_listing(body.listing_id, business_eligible=business_eligible)
            # #762: an ACTIVE variant of THIS listing with stock; price is the variant's.
            variant = resolve_variant_for_purchase(
                variant_set,
                listing=raw_listing,
                variant_id=request_body.get("listing_variant_id"),
                qty=body.qty,
            )
            variant_id = variant.id if variant is not None else None
            listing = overlay_listing_for_variant(raw_listing, variant_set, variant_id)
            existing = (
                client.table("cart_items")
                .select("qty, pickup_location_id, listing_variant_id")
                .eq("cart_id", cart_id)
                .eq("listing_id", body.listing_id)
                .limit(1)
                .execute()
            )
            rows = existing.data if isinstance(existing.data, list) else []
            previous = rows[0] if rows and isinstance(rows[0], dict) else None
            expected_qty = int(previous["qty"]) if previous else None
            previous_location = previous.get("pickup_location_id") if previous else None
            expected_location = str(previous_location) if previous_location else None
            if previous is not None and line_variant_id(previous) != variant_id:
                # One line per listing: another variant is refused, never swapped.
                raise _variant_conflict_error(
                    body.listing_id,
                    existing_variant_id=line_variant_id(previous),
                    variant_set=variant_set,
                )
            new_qty = (expected_qty or 0) + body.qty
            if variant is not None:
                resolve_variant_for_purchase(
                    variant_set, listing=raw_listing, variant_id=variant_id, qty=new_qty
                )
            location_id = _resolve_line_location_id(
                body.listing_id,
                pickup_location_id=body.pickup_location_id,
                fulfilment=body.fulfilment,
                delivery_lat=body.delivery_lat,
                delivery_lng=body.delivery_lng,
                existing_location_id=expected_location,
            )
            unit_price, wholesale = validate_item_qty_for_listing(
                listing=listing, qty=new_qty, business_eligible=business_eligible
            )
            _enforce_listing_cart_rules(listing, new_qty, location_id=location_id)
        except AppError:
            # Another HTTP request may have committed this same key since the
            # first read. Its replay wins over a now-invalid increment.
            if _committed_cart_add_replay(writer, cart_id, key, request_body):
                return False
            raise
        try:
            result = writer.rpc(
                "apply_cart_add_idempotent_v2",
                {
                    "p_cart_id": cart_id,
                    "p_user_id": owner.user_id,
                    "p_guest_token": owner.guest_token if owner.is_guest else None,
                    "p_key": key,
                    "p_body": request_body,
                    "p_listing_id": request_body["listing_id"],
                    "p_qty": body.qty,
                    "p_expected_qty": expected_qty,
                    "p_expected_location_id": expected_location,
                    "p_unit_price_ngwee": unit_price,
                    "p_wholesale": wholesale,
                    "p_location_id": location_id,
                    "p_listing_variant_id": variant_id,
                },
            ).execute()
        except APIError as exc:
            if exc.code == "P0001" and exc.message == "cart.idempotency_mismatch":
                raise AppError(
                    code="cart.idempotency_mismatch",
                    message="Idempotency key was already used for a different cart add",
                    http_status=409,
                ) from exc
            raise
        if result.data == "applied":
            return True
        if result.data == "replayed":
            return False
        if result.data != "stale":
            raise RuntimeError(f"Unexpected cart add RPC result: {result.data!r}")
        # Another add moved the line since validation. Re-read and revalidate.
    if _committed_cart_add_replay(writer, cart_id, key, request_body):
        return False
    raise AppError(
        code="cart.concurrent_add_retry",
        message="Cart changed during add; retry the same request",
        http_status=409,
    )


@router.post("/items", response_model=CartResponse)
def add_cart_item(
    body: CartItemInput,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    # Attribution validation only (M17-P05). Provided by the dependency rather
    # than imported, so the service-role client stays greppable to the allowlist
    # in tests/test_service_role_import_guard.py.
    service_client: Annotated[Any, Depends(get_supabase_client)],
    request: Request,
) -> CartResponse:
    key = request.headers.get("Idempotency-Key")
    if key is not None:
        if not _CART_ADD_KEY.fullmatch(key):
            raise AppError(
                code="cart.idempotency_key_invalid",
                message="Idempotency-Key must be 1–128 safe ASCII characters",
                http_status=422,
            )
        client = _db_client_for_owner(
            owner, settings=settings, user_token=_extract_bearer_token(request)
        )
        business_eligible = _business_eligible_for_user(owner.user_id)
        applied = _keyed_add_result(
            body=body,
            key=key,
            owner=owner,
            client=client,
            business_eligible=business_eligible,
        )
        if applied:
            keyed_line: dict[str, Any] = {"listing_id": body.listing_id, "qty": body.qty}
            if body.listing_variant_id is not None:
                keyed_line["listing_variant_id"] = body.listing_variant_id
            attributed_clip = validate_clip_attribution(
                service_client, clip_id=body.clip_id, listing_id=body.listing_id
            )
            if attributed_clip:
                keyed_line["clip_id"] = attributed_clip
            emit_cart_add(
                checkout_group_id=None,
                customer_id=owner.user_id,
                snapshot={"lines": [keyed_line]},
            )
        cart_id = owner.cart_id or ""
        items = _fetch_cart_items(client, cart_id)
        listings = fetch_listings_for_items(items)
        return _cart_response(
            cart_id=cart_id,
            items=items,
            listings_by_id=listings,
            business_eligible=business_eligible,
            customer_id=owner.user_id,
        )

    # Eligibility is resolved BEFORE the fetch: under D36 it decides whether the
    # listing is visible at all, not merely how it is priced.
    business_eligible = _business_eligible_for_user(owner.user_id)
    raw_listing = fetch_listing(body.listing_id, business_eligible=business_eligible)
    variant_set = _variant_set_for(body.listing_id)
    variant: ListingVariant | None = resolve_variant_for_purchase(
        variant_set, listing=raw_listing, variant_id=body.listing_variant_id, qty=body.qty
    )
    variant_id = variant.id if variant is not None else None
    # Price derivation below reads listing["price_ngwee"]: view it as the variant.
    listing = overlay_listing_for_variant(raw_listing, variant_set, variant_id)
    unit_price, wholesale = validate_item_qty_for_listing(
        listing=listing, qty=body.qty, business_eligible=business_eligible
    )
    location_id = _resolve_line_location_id(
        body.listing_id,
        pickup_location_id=body.pickup_location_id,
        fulfilment=body.fulfilment,
        delivery_lat=body.delivery_lat,
        delivery_lng=body.delivery_lng,
    )
    _enforce_listing_cart_rules(listing, body.qty, location_id=location_id)

    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""

    existing = (
        client.table("cart_items")
        .select("id, qty, pickup_location_id, listing_variant_id")
        .eq("cart_id", cart_id)
        .eq("listing_id", body.listing_id)
        .limit(1)
        .execute()
    )
    rows = existing.data if isinstance(existing.data, list) else []
    # Line WRITES go through the service client: migration 0086 revoked client
    # INSERT/UPDATE on cart_items so unit_price_ngwee/wholesale cannot be set
    # from outside this API (B0-P02a). Ownership is already established —
    # cart_id comes from _resolve_cart_owner (auth token or verified guest
    # cookie), never from request input — and every write below scopes on it.
    line_writer = service_db_client()
    if rows and isinstance(rows[0], dict):
        existing_location = rows[0].get("pickup_location_id")
        existing_location_id = (
            str(existing_location) if isinstance(existing_location, str) else None
        )
        existing_variant_id = line_variant_id(rows[0])
        if existing_variant_id != variant_id:
            # One line per listing: a different colour/size of the same listing
            # is refused rather than silently swapped or merged.
            raise _variant_conflict_error(
                body.listing_id,
                existing_variant_id=existing_variant_id,
                variant_set=variant_set,
            )
        new_qty = int(rows[0]["qty"]) + body.qty
        if variant is not None:
            resolve_variant_for_purchase(
                variant_set, listing=raw_listing, variant_id=variant_id, qty=new_qty
            )
        location_id = _resolve_line_location_id(
            body.listing_id,
            pickup_location_id=body.pickup_location_id,
            fulfilment=body.fulfilment,
            delivery_lat=body.delivery_lat,
            delivery_lng=body.delivery_lng,
            existing_location_id=existing_location_id,
        )
        unit_price, wholesale = validate_item_qty_for_listing(
            listing=listing, qty=new_qty, business_eligible=business_eligible
        )
        _enforce_listing_cart_rules(listing, new_qty, location_id=location_id)
        line_writer.table("cart_items").update(
            {
                "qty": new_qty,
                "unit_price_ngwee": unit_price,
                "wholesale": wholesale,
                "pickup_location_id": location_id,
            }
        ).eq("id", str(rows[0]["id"])).eq("cart_id", cart_id).execute()
    else:
        line_writer.table("cart_items").insert(
            {
                "cart_id": cart_id,
                "listing_id": body.listing_id,
                "qty": body.qty,
                "unit_price_ngwee": unit_price,
                "wholesale": wholesale,
                "pickup_location_id": location_id,
                **({"listing_variant_id": variant_id} if variant_id is not None else {}),
            }
        ).execute()

    # Fire-and-forget funnel event (cart_add); server operational, consent-independent.
    # snapshot.lines carries the listing so vendor analytics can attribute the view.
    line: dict[str, Any] = {"listing_id": body.listing_id, "qty": body.qty}
    if variant_id is not None:
        line["listing_variant_id"] = variant_id
    attributed_clip = validate_clip_attribution(
        service_client,
        clip_id=body.clip_id,
        listing_id=body.listing_id,
    )
    if attributed_clip:
        line["clip_id"] = attributed_clip
    emit_cart_add(
        checkout_group_id=None,
        customer_id=owner.user_id,
        snapshot={"lines": [line]},
    )

    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    return _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=business_eligible,
        customer_id=owner.user_id,
    )


def _free_own_checkout_holds(owner: CartOwner) -> None:
    """Release the signed-in buyer's own unordered checkout holds (#1550).

    A cart edit (remove, lower qty, save for later) makes any open checkout
    session stale. Without this its stock hold lingered until TTL and showed
    "Out of stock" in the same buyer's cart. Only this buyer's pending, never
    ordered and unpaid sessions are touched; best effort, the sweeper still
    reclaims at TTL.
    """
    if not owner.user_id:
        return
    try:
        from app.routers.checkout import _supersede_own_pending_sessions

        _supersede_own_pending_sessions(owner.user_id)
    except Exception:
        logger.warning("cart.free_own_holds_failed", exc_info=True)


@router.patch("/items/{listing_id}", response_model=CartResponse)
def update_cart_item(
    listing_id: str,
    body: CartItemUpdate,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> CartResponse:
    business_eligible = _business_eligible_for_user(owner.user_id)
    raw_listing = fetch_listing(listing_id, business_eligible=business_eligible)

    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""

    existing = (
        client.table("cart_items")
        .select(
            "pickup_location_id, rfq_thread_id, unit_price_ngwee, wholesale, listing_variant_id"
        )
        .eq("cart_id", cart_id)
        .eq("listing_id", listing_id)
        .limit(1)
        .execute()
    )
    existing_rows = existing.data if isinstance(existing.data, list) else []
    existing_location_id: str | None = None
    rfq_thread_id: str | None = None
    rfq_unit_price: int | None = None
    rfq_wholesale = False
    existing_variant_id: str | None = None
    if existing_rows and isinstance(existing_rows[0], dict):
        existing_variant_id = line_variant_id(existing_rows[0])
        raw_location = existing_rows[0].get("pickup_location_id")
        if isinstance(raw_location, str):
            existing_location_id = raw_location
        raw_rfq = existing_rows[0].get("rfq_thread_id")
        if isinstance(raw_rfq, str):
            rfq_thread_id = raw_rfq
            raw_price = existing_rows[0].get("unit_price_ngwee")
            if raw_price is not None:
                rfq_unit_price = int(raw_price)
            rfq_wholesale = bool(existing_rows[0].get("wholesale"))

    listing = raw_listing
    if rfq_thread_id is None:
        variant_set = _variant_set_for(listing_id)
        resolve_variant_for_purchase(
            variant_set, listing=raw_listing, variant_id=existing_variant_id, qty=body.qty
        )
        listing = overlay_listing_for_variant(raw_listing, variant_set, existing_variant_id)

    location_id = _resolve_line_location_id(
        listing_id,
        pickup_location_id=body.pickup_location_id,
        fulfilment=body.fulfilment,
        delivery_lat=body.delivery_lat,
        delivery_lng=body.delivery_lng,
        existing_location_id=existing_location_id,
    )
    if rfq_thread_id is not None and rfq_unit_price is not None:
        unit_price = rfq_unit_price
        wholesale = rfq_wholesale
    else:
        unit_price, wholesale = validate_item_qty_for_listing(
            listing=listing, qty=body.qty, business_eligible=business_eligible
        )
    _enforce_listing_cart_rules(listing, body.qty, location_id=location_id)

    # Service client for the same reason as add_cart_item: 0086 revoked client
    # writes on cart_items, and the price columns must come from this API's
    # re-derivation only. cart_id is from the resolved owner, so the .eq scope
    # is the authz.
    updated = (
        service_db_client()
        .table("cart_items")
        .update(
            {
                "qty": body.qty,
                "unit_price_ngwee": unit_price,
                "wholesale": wholesale,
                "pickup_location_id": location_id,
            }
        )
        .eq("cart_id", cart_id)
        .eq("listing_id", listing_id)
        .execute()
    )
    rows = updated.data if isinstance(updated.data, list) else []
    if not rows:
        raise AppError(
            code="cart.item_not_found",
            message="Cart item not found",
            http_status=404,
            details={"listing_id": listing_id},
        )

    _free_own_checkout_holds(owner)
    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    return _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=business_eligible,
        customer_id=owner.user_id,
    )


@router.delete("/items/{listing_id}", response_model=CartResponse)
def remove_cart_item(
    listing_id: str,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> CartResponse:
    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""

    deleted = (
        client.table("cart_items")
        .delete()
        .eq("cart_id", cart_id)
        .eq("listing_id", listing_id)
        .execute()
    )
    rows = deleted.data if isinstance(deleted.data, list) else []
    if not rows:
        raise AppError(
            code="cart.item_not_found",
            message="Cart item not found",
            http_status=404,
            details={"listing_id": listing_id},
        )

    _free_own_checkout_holds(owner)
    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    return _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=_business_eligible_for_user(owner.user_id),
        customer_id=owner.user_id,
    )


def _notice_responses_for_items(items: list[dict[str, Any]]) -> list[ChangeNoticeResponse]:
    from app.services.rfq.listing_cart_authority import is_rfq_pinned_line

    snapshots = [
        CartLineSnapshot(
            listing_id=str(item["listing_id"]),
            qty=int(item["qty"]),
            unit_price_ngwee=int(item["unit_price_ngwee"]),
            pickup_location_id=(
                str(item["pickup_location_id"])
                if isinstance(item.get("pickup_location_id"), str)
                else None
            ),
            listing_variant_id=line_variant_id(item),
        )
        for item in items
        if not is_rfq_pinned_line(item)
    ]
    result = revalidate_lines(snapshots)
    return [
        ChangeNoticeResponse(
            listing_id=notice.listing_id,
            kind=notice.kind,
            requested_qty=notice.requested_qty,
            available_qty=notice.available_qty,
            snapshot_price_ngwee=notice.snapshot_price_ngwee,
            current_price_ngwee=notice.current_price_ngwee,
        )
        for notice in result.notices
    ]


@router.post("/revalidate", response_model=RevalidateResponse)
def revalidate_cart(
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> RevalidateResponse:
    """Compare cart line snapshots to live listing price/stock (honest change notices)."""
    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""
    items = _fetch_cart_items(client, cart_id)
    notices = _notice_responses_for_items(items)
    return RevalidateResponse(notices=notices, has_changes=len(notices) > 0)


@router.post("/items/{listing_id}/save-for-later", response_model=SaveForLaterResponse)
def save_cart_item_for_later(
    listing_id: str,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> SaveForLaterResponse:
    """Remove a cart line and return product identity so the client can persist wishlist."""
    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""
    existing = (
        client.table("cart_items")
        .select("id")
        .eq("cart_id", cart_id)
        .eq("listing_id", listing_id)
        .limit(1)
        .execute()
    )
    rows = existing.data if isinstance(existing.data, list) else []
    if not rows:
        raise AppError(
            code="cart.item_not_found",
            message="Cart item not found",
            http_status=404,
            details={"listing_id": listing_id},
        )

    product_id: str | None = None
    product_slug: str | None = None
    service = service_db_client()
    wishlist_svc = SimpleNamespace(client=service)
    require_pilot_hide(wishlist_svc, WISHLIST_FLAG)

    listing_response = (
        service.table("vendor_listings")
        .select("product_id, products(id, slug)")
        .eq("id", listing_id)
        .limit(1)
        .execute()
    )
    listing_rows = listing_response.data if isinstance(listing_response.data, list) else []
    if listing_rows and isinstance(listing_rows[0], dict):
        row = listing_rows[0]
        raw_product = row.get("products")
        if isinstance(raw_product, dict):
            product_id = str(raw_product.get("id") or "") or None
            product_slug = str(raw_product.get("slug")).strip() if raw_product.get("slug") else None
        elif row.get("product_id"):
            product_id = str(row["product_id"])

    client.table("cart_items").delete().eq("cart_id", cart_id).eq(
        "listing_id", listing_id
    ).execute()
    _free_own_checkout_holds(owner)

    if owner.user_id and product_id:
        service.table("user_wishlist").upsert(
            {
                "user_id": owner.user_id,
                "product_id": product_id,
            },
            on_conflict="user_id,product_id",
        ).execute()

    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    cart = _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=_business_eligible_for_user(owner.user_id),
        customer_id=owner.user_id,
    )
    return SaveForLaterResponse(
        listing_id=listing_id,
        product_id=product_id,
        product_slug=product_slug,
        removed=True,
        cart=cart,
    )


def _merge_conflict_payload(conflicts: list[MergeConflict]) -> list[dict[str, Any]]:
    return [
        {
            "listing_id": conflict.listing_id,
            "code": conflict.code,
            "message_key": conflict.message_key,
            "details": conflict.details,
        }
        for conflict in conflicts
    ]


def _removed_merge_items(
    items: list[dict[str, Any]],
    remove_listing_ids: frozenset[str],
    variant_by_listing: dict[str, str | None] | None = None,
) -> list[dict[str, Any]]:
    quantities: dict[str, int] = {}
    for item in items:
        listing_id = str(item["listing_id"])
        if listing_id in remove_listing_ids:
            quantities[listing_id] = quantities.get(listing_id, 0) + int(item["qty"])
    variants = variant_by_listing or {}
    removed: list[dict[str, Any]] = []
    for listing_id in sorted(quantities):
        row: dict[str, Any] = {"listing_id": listing_id, "qty": quantities[listing_id]}
        if variants.get(listing_id):
            row["listing_variant_id"] = variants[listing_id]
        removed.append(row)
    return removed


def _variant_dropped_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Guest lines removed because the account cart holds another variant (#762)."""
    return [
        {
            "listing_id": str(item["listing_id"]),
            "qty": int(item["qty"]),
            **(
                {"listing_variant_id": line_variant_id(item)}
                if line_variant_id(item) is not None
                else {}
            ),
        }
        for item in items
    ]


def _price_proposal_terms(
    conflict: MergeConflict,
    *,
    user_id: str,
    user_cart_id: str,
    guest_cart_id: str,
    user_items: list[dict[str, Any]],
    guest_items: list[dict[str, Any]],
    authority: dict[str, Any],
) -> dict[str, Any]:
    """Bind consent to source lines and the authority used to quote this price."""
    listing_id = conflict.listing_id
    lines = [
        {"cart_id": cart_id, **item}
        for cart_id, items in ((user_cart_id, user_items), (guest_cart_id, guest_items))
        for item in items
        if str(item["listing_id"]) == listing_id
    ]
    lines.sort(key=lambda item: (item["cart_id"], str(item["id"])))
    listing = next(
        (row for row in authority.get("listings", []) if str(row.get("id")) == listing_id),
        None,
    )
    rfq_ids = {str(item["rfq_thread_id"]) for item in lines if item.get("rfq_thread_id")}
    relevant_authority = {
        "business_status": authority.get("business_status"),
        "listing": listing,
        "rfq_threads": sorted(
            (row for row in authority.get("rfq_threads", []) if str(row.get("id")) in rfq_ids),
            key=lambda row: str(row["id"]),
        ),
        "location_stock": sorted(
            (
                row
                for row in authority.get("location_stock", [])
                if str(row.get("listing_id")) == listing_id
            ),
            key=lambda row: str(row.get("location_id")),
        ),
    }
    revision = hashlib.sha256(
        json.dumps(relevant_authority, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "version": 1,
        "user_id": user_id,
        "user_cart_id": user_cart_id,
        "guest_cart_id": guest_cart_id,
        "listing_id": listing_id,
        "currency": "ZMW",
        "lines": lines,
        "quantity": sum(int(item["qty"]) for item in lines),
        "previous_unit_prices_ngwee": sorted({int(item["unit_price_ngwee"]) for item in lines}),
        "current_unit_price_ngwee": int(conflict.details["current_unit_price_ngwee"]),
        "wholesale": bool(listing and listing.get("wholesale")),
        "moq": int(listing.get("moq", 1)) if listing else 1,
        "price_tiers": listing.get("price_tiers") if listing else None,
        "authority_revision": revision,
    }


def _price_conflicts_with_proposals(
    conflicts: list[MergeConflict],
    *,
    settings: Settings,
    user_id: str,
    user_cart_id: str,
    guest_cart_id: str,
    user_items: list[dict[str, Any]],
    guest_items: list[dict[str, Any]],
    authority: dict[str, Any],
) -> list[MergeConflict]:
    result: list[MergeConflict] = []
    for conflict in conflicts:
        listing = next(
            (
                row
                for row in authority.get("listings", [])
                if str(row.get("id")) == conflict.listing_id
            ),
            None,
        )
        title = listing.get("display_name") if listing else None
        name = title if isinstance(title, str) and title.strip() else None
        if conflict.code != "cart.price_changed":
            result.append(
                MergeConflict(
                    listing_id=conflict.listing_id,
                    code=conflict.code,
                    message_key=conflict.message_key,
                    details={**conflict.details, "item_name": name},
                )
            )
            continue
        terms = _price_proposal_terms(
            conflict,
            user_id=user_id,
            user_cart_id=user_cart_id,
            guest_cart_id=guest_cart_id,
            user_items=user_items,
            guest_items=guest_items,
            authority=authority,
        )
        # RFQ-pinned prices require quote review; the ordinary price acceptance
        # path cannot silently turn a changed quote into a listing-priced line.
        can_accept = name is not None and not any(
            item.get("rfq_thread_id") for item in terms["lines"]
        )
        result.append(
            MergeConflict(
                listing_id=conflict.listing_id,
                code=conflict.code,
                message_key=conflict.message_key,
                details={
                    **conflict.details,
                    "item_name": name,
                    "currency": "ZMW",
                    "quantity": terms["quantity"],
                    "wholesale": terms["wholesale"],
                    "moq": terms["moq"],
                    "current_line_total_ngwee": (
                        terms["quantity"] * terms["current_unit_price_ngwee"]
                    ),
                    "proposal_token": jwt.encode(
                        {"typ": "cart_price_proposal", "terms": terms},
                        settings.supabase_service_role_key,
                        algorithm="HS256",
                    )
                    if can_accept
                    else None,
                },
            )
        )
    return result


def _validate_merge_resolution(
    body: CartMergeResolutionInput,
    conflicts: list[MergeConflict],
    settings: Settings,
) -> MergeResolution:
    conflicts_by_listing: dict[str, list[MergeConflict]] = {}
    for conflict in conflicts:
        conflicts_by_listing.setdefault(conflict.listing_id, []).append(conflict)

    accept_price_changes = frozenset(body.accept_price_changes)
    pickup_location_choices = dict(body.pickup_location_choices)
    remove_listing_ids = frozenset(body.remove_listing_ids)

    invalid_accepts = {
        listing_id
        for listing_id in accept_price_changes
        if not any(
            conflict.code == "cart.price_changed"
            for conflict in conflicts_by_listing.get(listing_id, [])
        )
    }
    invalid_pickups = {
        listing_id
        for listing_id, choice in pickup_location_choices.items()
        if not any(
            conflict.code == "cart.pickup_conflict"
            and choice
            in {
                conflict.details.get("user_pickup_location_id"),
                conflict.details.get("guest_pickup_location_id"),
            }
            for conflict in conflicts_by_listing.get(listing_id, [])
        )
    }
    invalid_removals = remove_listing_ids.difference(conflicts_by_listing)
    invalid_proposals = set(body.accepted_price_proposals).difference(accept_price_changes)
    for listing_id in accept_price_changes:
        price_conflict = next(
            (
                conflict
                for conflict in conflicts_by_listing.get(listing_id, [])
                if conflict.code == "cart.price_changed"
            ),
            None,
        )
        if price_conflict is None:
            continue
        supplied = body.accepted_price_proposals.get(listing_id)
        current = price_conflict.details.get("proposal_token")
        try:
            verified = jwt.decode(
                supplied or "", settings.supabase_service_role_key, algorithms=["HS256"]
            )
            current_verified = jwt.decode(
                str(current or ""), settings.supabase_service_role_key, algorithms=["HS256"]
            )
            if verified != current_verified or verified.get("typ") != "cart_price_proposal":
                invalid_proposals.add(listing_id)
        except InvalidTokenError:
            invalid_proposals.add(listing_id)
    if invalid_accepts or invalid_pickups or invalid_removals or invalid_proposals:
        raise AppError(
            code="cart.merge_conflict",
            message="Cart conflicts changed; review the current choices",
            http_status=409,
            details={
                "retry": False,
                "conflicts": _merge_conflict_payload(conflicts),
            },
        )

    return MergeResolution(
        accept_price_changes=accept_price_changes,
        pickup_location_choices=pickup_location_choices,
        remove_listing_ids=remove_listing_ids,
    )


@router.post("/merge", response_model=CartResponse)
def merge_cart_on_login(
    response: Response,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
    body: CartMergeResolutionInput | None = None,
) -> CartResponse:
    from app.services.cart.merge_atomic import (
        AtomicMergeOutcome,
        apply_login_cart_merge_atomic,
        fetch_cart_merge_authority,
    )

    guest_token = _resolve_guest_token(request, settings)
    user_client = get_user_client(current_user.token, settings)
    service = service_db_client()
    ensure_response = service.rpc("ensure_account_cart", {"p_user_id": current_user.id}).execute()
    user_cart_id = str(ensure_response.data)
    business_eligible = _business_eligible_for_user(current_user.id)
    variant_conflicts: list[MergeConflict] = []

    # Three deterministic optimistic attempts cover a concurrent ordinary cart
    # mutation without ever applying a stale proposal. A concurrent duplicate
    # login request becomes ALREADY_CONVERTED and never rewrites the account.
    for attempt in range(3):
        user_items = _fetch_cart_items(user_client, user_cart_id)
        guest_cart = fetch_active_cart_by_guest(guest_token) if guest_token is not None else None

        # No verified active guest cart means there is nothing to merge. In
        # particular, do not delete/reinsert the authenticated cart.
        if guest_cart is None or guest_token is None:
            break

        guest_cart_id = str(guest_cart["id"])
        source_guest_items = _fetch_cart_items(service, guest_cart_id)
        # #762: one line per listing. A guest line for a different variant of a
        # listing the account cart holds is not folded into it: it is removed
        # explicitly (audited, conserved by variant in the SQL RPC) and reported.
        user_variants = {str(item["listing_id"]): line_variant_id(item) for item in user_items}
        variant_conflicts = []
        variant_dropped: list[dict[str, Any]] = []
        guest_items = []
        for item in source_guest_items:
            listing_key = str(item["listing_id"])
            if listing_key in user_variants and user_variants[listing_key] != line_variant_id(item):
                variant_conflicts.append(
                    MergeConflict(
                        listing_id=listing_key,
                        code="cart.variant_conflict",
                        message_key="cart.variant_conflict",
                        details={"listing_id": listing_key, "retry": False},
                    )
                )
                variant_dropped.append(item)
                continue
            guest_items.append(item)
        variant_by_listing = {
            str(item["listing_id"]): line_variant_id(item) for item in guest_items + user_items
        }
        all_items = user_items + guest_items
        authority = fetch_cart_merge_authority(
            service,
            user_id=current_user.id,
            items=user_items + source_guest_items,
        )
        raw_listing_rows = authority.get("listings")
        listing_rows = raw_listing_rows if isinstance(raw_listing_rows, list) else []
        listings = {
            str(row["id"]): row for row in listing_rows if isinstance(row, dict) and row.get("id")
        }
        # Price/availability "as the line's variant" (#762 overlay), as the read path.
        from app.services.listings.variants import load_variant_sets, overlay_listings_for_items

        listings = overlay_listings_for_items(
            all_items, listings, load_variant_sets(service, listings.keys())
        )
        raw_rfq_rows = authority.get("rfq_threads")
        rfq_rows = raw_rfq_rows if isinstance(raw_rfq_rows, list) else []
        rfq_threads_by_id = {
            str(row["id"]): row for row in rfq_rows if isinstance(row, dict) and row.get("id")
        }
        stock_rows = authority.get("location_stock")
        location_stock = (
            [row for row in stock_rows if isinstance(row, dict)]
            if isinstance(stock_rows, list)
            else []
        )
        business_eligible = _business_eligible_for_user(current_user.id)

        _, current_conflicts = merge_cart_items(
            user_items=user_items,
            guest_items=guest_items,
            listings_by_id=listings,
            business_eligible=business_eligible,
            customer_id=current_user.id,
            rfq_threads_by_id=rfq_threads_by_id,
            location_stock=location_stock,
        )
        current_conflicts = _price_conflicts_with_proposals(
            current_conflicts,
            settings=settings,
            user_id=current_user.id,
            user_cart_id=user_cart_id,
            guest_cart_id=guest_cart_id,
            user_items=user_items,
            guest_items=guest_items,
            authority=authority,
        )

        resolution = (
            _validate_merge_resolution(body, current_conflicts, settings)
            if body is not None
            else MergeResolution()
        )
        merged_items, conflicts = merge_cart_items(
            user_items=user_items,
            guest_items=guest_items,
            listings_by_id=listings,
            business_eligible=business_eligible,
            customer_id=current_user.id,
            rfq_threads_by_id=rfq_threads_by_id,
            location_stock=location_stock,
            resolution=resolution,
        )
        if conflicts:
            conflicts = _price_conflicts_with_proposals(
                conflicts,
                settings=settings,
                user_id=current_user.id,
                user_cart_id=user_cart_id,
                guest_cart_id=guest_cart_id,
                user_items=user_items,
                guest_items=guest_items,
                authority=authority,
            )
            raise AppError(
                code="cart.merge_conflict",
                message="Review cart conflicts before continuing",
                http_status=409,
                details={
                    "retry": False,
                    "conflicts": _merge_conflict_payload(conflicts),
                },
            )

        outcome = apply_login_cart_merge_atomic(
            service,
            user_id=current_user.id,
            user_cart_id=user_cart_id,
            guest_cart_id=guest_cart_id,
            guest_token=guest_token,
            expected_user_items=user_items,
            expected_guest_items=source_guest_items,
            expected_authority=authority,
            merged_items=merged_items,
            removed_items=_removed_merge_items(
                all_items, resolution.remove_listing_ids, variant_by_listing
            )
            + _variant_dropped_items(variant_dropped),
            resolution={
                "accept_price_changes": sorted(resolution.accept_price_changes),
                "pickup_location_choices": resolution.pickup_location_choices,
                "remove_listing_ids": sorted(resolution.remove_listing_ids),
                "variant_conflict_listing_ids": sorted(
                    {str(item["listing_id"]) for item in variant_dropped}
                ),
            },
            variant_by_listing=variant_by_listing,
        )
        if outcome not in {
            AtomicMergeOutcome.STALE_SNAPSHOT,
            AtomicMergeOutcome.STALE_AUTHORITY,
        }:
            break
        if attempt == 2:
            raise AppError(
                code="cart.merge_conflict",
                message="Cart changed while sign-in merge was being prepared",
                http_status=409,
                details={"retry": True},
            )

    _clear_guest_cookie(response)

    final_items = _fetch_cart_items(user_client, user_cart_id)
    listings = fetch_listings_for_items(final_items)
    return _cart_response(
        cart_id=user_cart_id,
        items=final_items,
        listings_by_id=listings,
        business_eligible=business_eligible,
        conflicts=variant_conflicts or None,
        customer_id=current_user.id,
    )


@router.post("/rfq/{rfq_id}/accept", response_model=CartResponse)
def accept_rfq_into_cart(
    rfq_id: str,
    body: AcceptRfqCartRequest,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    request: Request,
) -> CartResponse:
    """Convert an accepted vendor quote into a cart line at the quoted ngwee price."""
    if owner.is_guest or owner.user_id is None:
        raise AppError(
            code="cart.auth_required",
            message="Sign in to accept a quote into your cart",
            http_status=401,
            details={},
        )

    from app.routers.rfq import load_rfq_for_cart_accept

    service = service_db_client()
    rfq_row = load_rfq_for_cart_accept(
        service,
        rfq_id=rfq_id,
        customer_id=owner.user_id,
    )
    listing_id = str(rfq_row["listing_id"])
    quote_price = int(rfq_row["quote_price_ngwee"])
    if body.expected_price_ngwee is not None and body.expected_price_ngwee != quote_price:
        raise AppError(
            code="rfq.price_changed",
            message="The quoted price has changed. Check the new price before accepting.",
            http_status=409,
            details={},
        )

    business_eligible = _business_eligible_for_user(owner.user_id)
    listing = fetch_listing(listing_id, business_eligible=business_eligible)
    location_id = _resolve_line_location_id(
        listing_id,
        pickup_location_id=body.pickup_location_id,
        fulfilment=body.fulfilment,
        delivery_lat=body.delivery_lat,
        delivery_lng=body.delivery_lng,
    )
    _enforce_listing_cart_rules(listing, body.qty, location_id=location_id)

    client = _db_client_for_owner(
        owner,
        settings=settings,
        user_token=_extract_bearer_token(request),
    )
    cart_id = owner.cart_id or ""
    line_writer = service_db_client()

    from app.services.rfq.listing_thread_state import (
        accept_quoted_for_customer,
        release_accept,
    )

    # Claim the quote before touching the cart, so a request that loses a race
    # (reject, re-quote, second accept) leaves no cart line behind.
    accept_quoted_for_customer(service, thread=rfq_row, customer_id=owner.user_id)
    try:
        existing = (
            client.table("cart_items")
            .select("id, qty, pickup_location_id")
            .eq("cart_id", cart_id)
            .eq("listing_id", listing_id)
            .limit(1)
            .execute()
        )
        rows = existing.data if isinstance(existing.data, list) else []

        line_payload = {
            "qty": body.qty,
            "unit_price_ngwee": quote_price,
            "wholesale": False,
            "pickup_location_id": location_id,
            "rfq_thread_id": rfq_id,
        }

        if rows and isinstance(rows[0], dict):
            line_writer.table("cart_items").update(line_payload).eq("id", str(rows[0]["id"])).eq(
                "cart_id", cart_id
            ).execute()
        else:
            line_writer.table("cart_items").insert(
                {
                    "cart_id": cart_id,
                    "listing_id": listing_id,
                    **line_payload,
                }
            ).execute()
    except Exception:
        release_accept(service, thread_id=rfq_id, customer_id=owner.user_id)
        raise

    items = _fetch_cart_items(client, cart_id)
    listings = fetch_listings_for_items(items)
    return _cart_response(
        cart_id=cart_id,
        items=items,
        listings_by_id=listings,
        business_eligible=business_eligible,
        customer_id=owner.user_id,
    )


# ---------------------------------------------------------------------------
# F1 — "Buy again": rebuild the cart from a delivered/completed order
# ---------------------------------------------------------------------------

_REORDERABLE_STATUSES = frozenset({"delivered", "completed"})
_REORDER_MAX_LINES = 50
#: Reuses the declared ``write_sensitive`` rate scope (no new manifest entry).
_REORDER_RATE_SCOPE = "write_sensitive"
_REORDER_RATE_LIMIT = 10

ReorderSkipReason = Literal["unavailable", "out_of_stock", "variant_unavailable"]


class ReorderAddedLine(StrictModel):
    listing_id: str
    title: str
    qty: int
    unit_price_ngwee: int


class ReorderSkippedLine(StrictModel):
    listing_id: str
    title: str
    reason: ReorderSkipReason


class ReorderPriceChange(StrictModel):
    listing_id: str
    title: str
    previous_unit_price_ngwee: int
    current_unit_price_ngwee: int


class ReorderResponse(StrictModel):
    order_id: str
    added: list[ReorderAddedLine]
    skipped: list[ReorderSkippedLine]
    price_changes: list[ReorderPriceChange]


def _reorder_skip_reason(exc: AppError) -> ReorderSkipReason:
    code = exc.code
    if code in {"cart.variant_unavailable", "cart.variant_invalid", "cart.variant_required"}:
        return "variant_unavailable"
    if "stock" in code or code in {"cart.insufficient_stock", "cart.qty_exceeds_stock"}:
        return "out_of_stock"
    return "unavailable"


def _load_owned_reorder_lines(service: Any, *, order_id: str, user_id: str) -> list[dict[str, Any]]:
    """Product lines of one of the caller's OWN delivered/completed orders.

    Unknown ids and other customers' orders answer the same 404 (no existence leak).
    """
    not_found = AppError(code="not_found", message="Order not found", http_status=404)
    try:
        order_id = str(uuid.UUID(order_id))
    except ValueError as exc:
        raise not_found from exc
    order = (
        service.table("orders")
        .select("id, customer_id, status")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = order.data if order is not None and isinstance(order.data, dict) else None
    if row is None or str(row.get("customer_id")) != user_id:
        raise not_found
    if str(row.get("status")) not in _REORDERABLE_STATUSES:
        raise AppError(
            code="cart.reorder_not_available",
            message="Only delivered or completed orders can be bought again",
            http_status=409,
        )
    items = (
        service.table("order_items")
        .select(
            "id, qty, unit_price_ngwee, title_snapshot, item_kind, "
            "order_item_products(listing_id, listing_variant_id)"
        )
        .eq("order_id", order_id)
        .execute()
    )
    lines: list[dict[str, Any]] = []
    for item in items.data if isinstance(items.data, list) else []:
        if not isinstance(item, dict) or item.get("item_kind", "product") != "product":
            continue
        link = item.get("order_item_products")
        if isinstance(link, list):
            link = link[0] if link else None
        if not isinstance(link, dict) or not link.get("listing_id"):
            continue
        title = item.get("title_snapshot")
        lines.append(
            {
                "listing_id": str(link["listing_id"]),
                "listing_variant_id": (
                    str(link["listing_variant_id"]) if link.get("listing_variant_id") else None
                ),
                "qty": int(item["qty"]),
                "previous_unit_price_ngwee": int(item["unit_price_ngwee"]),
                "title": str(title).strip() if isinstance(title, str) and title.strip() else "Item",
            }
        )
    return lines[:_REORDER_MAX_LINES]


@router.post("/reorder/{order_id}", response_model=ReorderResponse)
def reorder_into_cart(
    order_id: str,
    owner: Annotated[CartOwner, Depends(_resolve_cart_owner)],
    settings: Annotated[Settings, Depends(get_settings)],
    service_client: Annotated[Any, Depends(get_supabase_client)],
    request: Request,
) -> ReorderResponse:
    """Re-add a past order's lines at CURRENT price and stock through the atomic add path.

    Each line goes through the same keyed add (``apply_cart_add_idempotent_v2``) as
    ``POST /cart/items``, so merge, variant, stock and class rules all apply. Lines that
    cannot be added are reported (never silently dropped), and lines whose price moved
    are returned so the customer sees the change before checkout.
    """
    if owner.is_guest or owner.user_id is None:
        raise AppError(
            code="cart.auth_required",
            message="Sign in to buy again",
            http_status=401,
            details={},
        )
    allowed, retry_after = bump_rate_counter(
        scope=_REORDER_RATE_SCOPE,
        key=f"reorder:{owner.user_id}",
        window=timedelta(minutes=1),
        limit=_REORDER_RATE_LIMIT,
        client=getattr(service_client, "client", service_client),
    )
    if not allowed:
        raise_rate_limited(
            retry_after=retry_after,
            message_key="cart.reorder.rateLimited",
            message="Too many buy-again requests",
        )

    lines = _load_owned_reorder_lines(service_db_client(), order_id=order_id, user_id=owner.user_id)
    client = _db_client_for_owner(
        owner, settings=settings, user_token=_extract_bearer_token(request)
    )
    business_eligible = _business_eligible_for_user(owner.user_id)
    supplied = request.headers.get("Idempotency-Key")
    base_key = supplied if supplied and _CART_ADD_KEY.fullmatch(supplied[:64]) else uuid.uuid4().hex
    base_key = base_key[:64]

    added: list[tuple[dict[str, Any], int]] = []
    skipped: list[ReorderSkippedLine] = []
    for index, line in enumerate(lines):
        body = CartItemInput(
            listing_id=line["listing_id"],
            qty=line["qty"],
            listing_variant_id=line["listing_variant_id"],
        )
        try:
            _keyed_add_result(
                body=body,
                key=f"reorder:{base_key}:{index}",
                owner=owner,
                client=client,
                business_eligible=business_eligible,
            )
        except AppError as exc:
            if exc.code in {"cart.idempotency_mismatch", "cart.concurrent_add_retry"}:
                raise
            skipped.append(
                ReorderSkippedLine(
                    listing_id=line["listing_id"],
                    title=line["title"],
                    reason=_reorder_skip_reason(exc),
                )
            )
            continue
        added.append((line, index))

    current_prices: dict[str, int] = {}
    if added:
        for row in _fetch_cart_items(client, owner.cart_id or ""):
            current_prices[str(row.get("listing_id"))] = int(row.get("unit_price_ngwee") or 0)

    added_out: list[ReorderAddedLine] = []
    changes: list[ReorderPriceChange] = []
    for line, _index in added:
        current = current_prices.get(line["listing_id"], line["previous_unit_price_ngwee"])
        added_out.append(
            ReorderAddedLine(
                listing_id=line["listing_id"],
                title=line["title"],
                qty=line["qty"],
                unit_price_ngwee=current,
            )
        )
        if current != line["previous_unit_price_ngwee"]:
            changes.append(
                ReorderPriceChange(
                    listing_id=line["listing_id"],
                    title=line["title"],
                    previous_unit_price_ngwee=line["previous_unit_price_ngwee"],
                    current_unit_price_ngwee=current,
                )
            )
    return ReorderResponse(
        order_id=str(uuid.UUID(order_id)),
        added=added_out,
        skipped=skipped,
        price_changes=changes,
    )
