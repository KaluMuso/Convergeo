from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.core.ratelimit_policies import enforce_registered_policy
from app.core.supabase import get_user_client
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.checkout import (
    AreaZoneInactiveError,
    _ensure_session_active,
    _extract_data,
    _load_delivery_zones,
    _rederive_line_prices,
    area_zone,
    compute_group_delivery_fee_ngwee,
    load_zone_fees,
    resolve_address_zone,
)
from app.routers.checkout_payment import (
    _load_cod_cap_ngwee,
    _validate_payment_method,
    require_verified_phone_for_cod,
)
from app.services.cart.grouping import listing_display_title
from app.services.cart.store import fetch_listings_for_items
from app.services.cart.tickets import (
    TicketCartLine,
    load_cart_ticket_lines,
    load_session_holds,
    match_holds,
    require_purchasable,
)
from app.services.cart.totals import line_total_ngwee
from app.services.coupons.rules import MIN_PAYABLE_NGWEE, CouponError, quote_coupon
from app.services.coupons.store import (
    COUPONS_FLAG,
    GIFT_ORDERS_FLAG,
    build_discount_lines,
    coupon_app_error,
    load_coupon_by_id,
    require_flag,
)
from app.services.kyc.caps import enforce_first_order_caps_for_vendors
from app.services.logistics.area_pricing import load_settings
from app.services.logistics.delivery_pricing import RawLine, price_checkout_delivery
from app.services.offers.apply import expand_unified_for_order
from app.services.orders.create import (
    CartLineInput,
    CouponOrderPlan,
    CreateOrdersResult,
    VendorFulfilmentInput,
    create_orders_atomic,
    replay_if_completed,
)
from app.services.orders.events import emit_order_placed_funnel
from app.services.orders.fulfilment import (
    DeclaredGroup,
    StoredChoice,
    authoritative_vendor_groups,
    needs_delivery,
    parse_stored_choices,
    stored_area_fees,
)
from app.services.orders.n8n_payload import build_order_created_payload, load_customer_mask
from app.services.orders.ticket_lane import build_ticket_order
from app.services.pilot_gate import require_events_live
from app.services.webhooks.n8n_dispatch import schedule_n8n_webhook
from app.services.wholesale.access import wholesale_pricing_eligible
from app.settings import Settings, get_settings
from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, Field
from supabase import Client

router = APIRouter(
    prefix="/orders",
    tags=["orders"],
    dependencies=[Depends(enforce_registered_policy)],
)


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Client: ...


class VendorGroupRequest(BaseModel):
    vendor_id: str
    fulfilment: Literal["delivery", "pickup"]
    delivery_zone: str | None = None
    delivery_fee_ngwee: int = Field(ge=0)
    subtotal_ngwee: int = Field(ge=0)


class CreateOrderRequest(BaseModel):
    session_id: str
    idempotency_key: str = Field(min_length=1, max_length=200)
    method: Literal["momo", "card", "cod"]
    rail: str | None = None
    payer_number: str | None = Field(default=None, max_length=20)
    address_id: str | None = None
    #: One entry per product vendor. Empty only for a tickets-only checkout.
    groups: list[VendorGroupRequest] = Field(default_factory=list, max_length=50)


class CreatedOrderItemOut(BaseModel):
    order_item_id: str
    listing_id: str
    qty: int
    unit_price_ngwee: int
    line_total_ngwee: int


class CreatedOrderOut(BaseModel):
    order_id: str
    vendor_id: str
    fulfilment: Literal["delivery", "pickup"]
    delivery_zone: str | None = None
    delivery_fee_ngwee: int
    subtotal_ngwee: int
    cod: bool
    commission_snapshot: dict[str, object]
    items: list[CreatedOrderItemOut]


class CreateOrderResponse(BaseModel):
    checkout_group_id: str
    idempotency_key: str
    status: str
    subtotal_ngwee: int
    delivery_fee_ngwee: int
    total_ngwee: int
    replayed: bool
    orders: list[CreatedOrderOut]


def _fetch_active_cart_by_user(client: Client, user_id: str) -> dict[str, object]:
    response = (
        client.table("carts")
        .select("id, user_id, status")
        .eq("user_id", user_id)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    rows = response.data
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0]
    raise AppError(
        code="checkout.cart_empty",
        message="Your cart is empty",
        http_status=400,
        details={"redirect_to": "cart"},
    )


def _fetch_cart_items(client: Client, cart_id: str) -> list[dict[str, object]]:
    response = (
        client.table("cart_items")
        .select(
            "id, cart_id, listing_id, qty, unit_price_ngwee, wholesale, rfq_thread_id, "
            "listing_variant_id"
        )
        .eq("cart_id", cart_id)
        .execute()
    )
    rows = response.data
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def _variant_line_fields(
    item: dict[str, object], listing: dict[str, object]
) -> tuple[str | None, dict[str, Any] | None]:
    """Variant id + immutable label snapshot for an order line (empty if none)."""
    raw_variant = item.get("listing_variant_id")
    if not isinstance(raw_variant, str) or not raw_variant:
        return None, None
    return raw_variant, {
        "listing_variant_id": raw_variant,
        "sku": listing.get("_variant_sku"),
        "options": listing.get("_variant_options") or [],
        "image_public_id": listing.get("_variant_image_public_id"),
    }


def _to_response(result: CreateOrdersResult) -> CreateOrderResponse:
    return CreateOrderResponse(
        checkout_group_id=result.checkout_group_id,
        idempotency_key=result.idempotency_key,
        status=result.status,
        subtotal_ngwee=result.subtotal_ngwee,
        delivery_fee_ngwee=result.delivery_fee_ngwee,
        total_ngwee=result.total_ngwee,
        replayed=result.replayed,
        orders=[
            CreatedOrderOut(
                order_id=order.order_id,
                vendor_id=order.vendor_id,
                fulfilment=order.fulfilment,
                delivery_zone=order.delivery_zone,
                delivery_fee_ngwee=order.delivery_fee_ngwee,
                subtotal_ngwee=order.subtotal_ngwee,
                cod=order.cod,
                commission_snapshot=order.commission_snapshot,
                items=[
                    CreatedOrderItemOut(
                        order_item_id=item.order_item_id,
                        listing_id=item.listing_id,
                        qty=item.qty,
                        unit_price_ngwee=item.unit_price_ngwee,
                        line_total_ngwee=item.line_total_ngwee,
                    )
                    for item in order.items
                ],
            )
            for order in result.orders
        ],
    )


def _schedule_order_created_webhooks(
    background_tasks: BackgroundTasks,
    *,
    service: ServiceRoleClient,
    result: CreateOrdersResult,
    customer_id: str,
    settings: Settings,
) -> None:
    if result.replayed:
        return
    customer = load_customer_mask(service.client, customer_id)
    for order in result.orders:
        payload = build_order_created_payload(
            order=order,
            checkout_group_id=result.checkout_group_id,
            customer=customer,
        )
        schedule_n8n_webhook(
            background_tasks,
            event="order.created",
            data=payload,
            settings=settings,
        )


def _load_own_address(
    service: ServiceRoleClient, *, address_id: str, customer_id: str
) -> dict[str, Any]:
    response = (
        service.client.table("addresses")
        .select("id, landmark, lat, lng, area_slug")
        .eq("id", address_id)
        .eq("user_id", customer_id)
        .maybe_single()
        .execute()
    )
    row = _extract_data(response)
    if not isinstance(row, dict):
        raise AppError(
            code="checkout.address_invalid",
            message="Delivery address was not found for this account",
            http_status=422,
            details={"field": "address_id"},
        )
    return row


def _coord(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def _authoritative_groups(
    service: ServiceRoleClient,
    *,
    customer_id: str,
    address_id: str | None,
    cart_lines: list[CartLineInput],
    stored_choices: dict[str, StoredChoice],
    declared: list[VendorGroupRequest],
    wholesale_by_cart_item: dict[str, bool] | None = None,
) -> list[VendorFulfilmentInput]:
    """Re-price every vendor group from server state (see services/orders/fulfilment)."""
    zone_fees: dict[str, int] = {}
    address_zone: str | None = None
    if needs_delivery(stored_choices) and address_id is not None:
        zones = _load_delivery_zones(service)
        zone_fees = load_zone_fees(zones)
        address = _load_own_address(service, address_id=address_id, customer_id=customer_id)
        landmark = address.get("landmark")
        slug = address.get("area_slug")
        try:
            address_zone = area_zone(service, zones, slug if isinstance(slug, str) else None)
            zone_open = True
        except AreaZoneInactiveError:
            zone_open = False
        if address_zone is None and zone_open:
            address_zone = resolve_address_zone(
                service,
                zones,
                lat=_coord(address.get("lat")),
                lng=_coord(address.get("lng")),
                landmark=landmark if isinstance(landmark, str) else None,
            )
    group_fees = (
        stored_area_fees(
            stored_choices,
            now=datetime.now(UTC),
            ttl_minutes=load_settings(service.client).quote_ttl_minutes,
        )
        if any(choice.area_fee_ngwee is not None for choice in stored_choices.values())
        else None
    )

    def compute_fee(subtotal_ngwee: int, zone_key: str | None) -> int:
        return compute_group_delivery_fee_ngwee(
            subtotal_ngwee=subtotal_ngwee,
            zone_key=zone_key,
            zone_fees=zone_fees,
        )

    wholesale = wholesale_by_cart_item or {}
    pricing = price_checkout_delivery(
        service.client,
        raw_lines=[
            RawLine(
                vendor_id=line.vendor_id,
                listing_id=line.listing_id,
                qty=line.qty,
                unit_price_ngwee=line.unit_price_ngwee,
                wholesale=wholesale.get(line.cart_item_id, False),
            )
            for line in cart_lines
        ],
        delivery_zones={
            vendor_id: (address_zone if choice.fulfilment == "delivery" else None)
            for vendor_id, choice in stored_choices.items()
        },
        zone_fees=zone_fees,
        group_fees=group_fees,
    )

    return authoritative_vendor_groups(
        cart_lines=cart_lines,
        stored_choices=stored_choices,
        declared_groups=[
            DeclaredGroup(
                vendor_id=group_req.vendor_id,
                fulfilment=group_req.fulfilment,
                delivery_zone=group_req.delivery_zone,
                delivery_fee_ngwee=group_req.delivery_fee_ngwee,
                subtotal_ngwee=group_req.subtotal_ngwee,
            )
            for group_req in declared
        ],
        address_zone=address_zone,
        compute_fee=compute_fee,
        pricing=pricing,
    )


def _coupon_plan(
    service: ServiceRoleClient,
    *,
    group: dict[str, Any],
    customer_id: str,
    cart_lines: list[CartLineInput],
    delivery_fee_ngwee: int,
) -> CouponOrderPlan | None:
    """Re-derive the coupon from authoritative lines; it must match what was shown."""
    coupon_id = group.get("coupon_id")
    discount = group.get("discount_ngwee")
    if not isinstance(coupon_id, str) or not isinstance(discount, int) or discount <= 0:
        return None
    require_flag(service, COUPONS_FLAG)
    subtotal = sum(line_total_ngwee(line.qty, line.unit_price_ngwee) for line in cart_lines)
    try:
        rule = load_coupon_by_id(service, coupon_id)
        quote = quote_coupon(
            rule,
            build_discount_lines(
                service,
                (
                    (
                        line.listing_id,
                        line.vendor_id,
                        line_total_ngwee(line.qty, line.unit_price_ngwee),
                    )
                    for line in cart_lines
                ),
                needs_categories=rule.scope == "category",
            ),
            now=datetime.now(UTC),
            user_id=customer_id,
            max_discount_ngwee=subtotal + delivery_fee_ngwee - MIN_PAYABLE_NGWEE,
        )
    except CouponError as exc:
        raise coupon_app_error(exc) from exc
    if quote.discount_ngwee != discount:
        raise AppError(
            code="coupon.changed",
            message="The coupon amount changed; apply it again",
            http_status=409,
            details={"message_key": "checkout.coupon.errors.changed"},
        )
    return CouponOrderPlan(
        coupon_id=quote.coupon_id,
        funder=quote.funder,
        discount_ngwee=quote.discount_ngwee,
        line_discounts=dict(quote.line_discounts),
    )


def _checkout_is_gift(service: ServiceRoleClient, session_id: str) -> bool:
    response = (
        service.client.table("gift_details")
        .select("checkout_group_id")
        .eq("checkout_group_id", session_id)
        .limit(1)
        .execute()
    )
    data = getattr(response, "data", None)
    if not (isinstance(data, list) and data):
        return False
    require_flag(service, GIFT_ORDERS_FLAG)
    return True


@router.post("", response_model=CreateOrderResponse)
async def create_orders(
    body: CreateOrderRequest,
    background_tasks: BackgroundTasks,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    service: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> CreateOrderResponse:
    _ensure_session_active(service, body.session_id, current_user.id)

    # A retried submit (double tap, lost response on a slow link) must get its
    # orders back before anything below re-reads a cart the order already emptied.
    replayed = replay_if_completed(
        service.client,
        session_id=body.session_id,
        customer_id=current_user.id,
        idempotency_key=body.idempotency_key,
    )
    if replayed is not None:
        return _to_response(replayed)

    group_response = (
        service.client.table("checkout_groups")
        .select(
            "subtotal_ngwee, delivery_fee_ngwee, total_ngwee, fulfilment_choices, "
            "coupon_id, discount_ngwee"
        )
        .eq("id", body.session_id)
        .eq("customer_id", current_user.id)
        .maybe_single()
        .execute()
    )
    group = _extract_data(group_response)
    if not isinstance(group, dict):
        raise AppError(
            code="checkout.session_not_found",
            message="Checkout session not found",
            http_status=404,
            details={"session_id": body.session_id},
        )

    total = int(group.get("total_ngwee", 0))

    cod_cap = _load_cod_cap_ngwee(service)
    _validate_payment_method(
        method=body.method,
        rail=body.rail,
        payer_number=body.payer_number,
        total_ngwee=total,
        cod_cap_ngwee=cod_cap,
    )
    require_verified_phone_for_cod(
        service, method=body.method, user_id=current_user.id, session_id=body.session_id
    )

    # Delivery vs pickup comes from what the fulfilment step recorded, never
    # from the request body.
    stored_choices = parse_stored_choices(group.get("fulfilment_choices"))
    if needs_delivery(stored_choices) and not body.address_id:
        raise AppError(
            code="checkout.address_required",
            message="Delivery address is required when any group uses delivery",
            http_status=422,
        )

    user_client = get_user_client(current_user.token, settings)
    ticket_lines: list[TicketCartLine] = []
    try:
        cart = _fetch_active_cart_by_user(user_client, current_user.id)
        cart_id = str(cart["id"])
        items = _fetch_cart_items(user_client, cart_id)
        ticket_lines = load_cart_ticket_lines(cart_id, client=service.client)
        if ticket_lines:
            require_events_live(service)
        if not items and not ticket_lines:
            raise AppError(
                code="checkout.cart_empty",
                message="Your cart is empty",
                http_status=400,
            )
    except AppError as exc:
        if exc.code != "checkout.cart_empty":
            raise
        # A concurrent submit of this same session may have just committed and
        # emptied the cart between the check above and this read.
        raced = replay_if_completed(
            service.client,
            session_id=body.session_id,
            customer_id=current_user.id,
            idempotency_key=body.idempotency_key,
        )
        if raced is None:
            raise
        return _to_response(raced)

    listings_by_id = fetch_listings_for_items(
        [dict(item) for item in items if isinstance(item, dict)]
    )
    # Wholesale/tier pricing only for a verified business buyer with the
    # ``wholesale_buyer`` flag ON; everyone else re-derives at retail.
    items = _rederive_line_prices(
        [dict(item) for item in items if isinstance(item, dict)],
        listings_by_id,
        business_eligible=wholesale_pricing_eligible(service, current_user.id),
        service=service,
        customer_id=current_user.id,
    )

    cart_lines: list[CartLineInput] = []
    for item in items:
        listing_id = str(item["listing_id"])
        listing = listings_by_id.get(listing_id, {})
        # Most listings carry no override; fall back to the product name so the
        # order line keeps a real title (admin/vendor order views read it).
        title = listing_display_title(listing)
        qty_raw = item.get("qty", 0)
        price_raw = item.get("unit_price_ngwee", 0)
        if not isinstance(qty_raw, int) or not isinstance(price_raw, int):
            raise AppError(
                code="orders.invalid_cart_line",
                message="Cart line has invalid quantity or price",
                http_status=409,
            )
        variant_id, variant_snapshot = _variant_line_fields(item, listing)
        cart_lines.append(
            CartLineInput(
                cart_item_id=str(item["id"]),
                listing_id=listing_id,
                vendor_id=str(listing.get("vendor_id", "")),
                qty=qty_raw,
                unit_price_ngwee=price_raw,
                title_snapshot=title,
                listing_variant_id=variant_id,
                variant_snapshot=variant_snapshot,
                wholesale=item.get("wholesale") is True,
            )
        )

    # W8 offers (flag `bundles`): re-priced from live offers with the same engine
    # the fulfilment step used for the session total; split / gift lines carry
    # the frozen offer pricing into order_items. A mismatch with the session
    # (offer ended in between) surfaces as orders.totals_mismatch below.
    # Unified checkout: event tickets are priced in the same engine pass (an
    # offer may span a product and a ticket) and must be exactly covered by the
    # capacity the session claimed. Tickets are prepaid only.
    ticket_order = None
    if ticket_lines:
        require_purchasable(ticket_lines)
        if body.method == "cod":
            raise AppError(
                code="checkout.cod_not_allowed",
                message="Event tickets must be paid online",
                http_status=422,
                details={"message_key": "checkout.payment.codNotForTickets", "field": "method"},
            )
        holds = match_holds(ticket_lines, load_session_holds(body.session_id))
    cart_lines, priced_tickets, _priced = expand_unified_for_order(
        cart_lines, ticket_lines, service.client, customer_id=current_user.id
    )
    if ticket_lines:
        ticket_order = build_ticket_order(priced_tickets, holds)

    vendor_groups = _authoritative_groups(
        service,
        customer_id=current_user.id,
        address_id=body.address_id,
        cart_lines=cart_lines,
        stored_choices=stored_choices,
        declared=body.groups,
        wholesale_by_cart_item={
            str(item["id"]): item.get("wholesale") is True
            for item in items
            if isinstance(item, dict) and "id" in item
        },
    )

    # D9 T1 first-order ≤K500: server-side, every payment method (not just COD).
    # Totals from cart lines (authoritative) + per-vendor delivery fee.
    per_vendor_subtotal: dict[str, int] = defaultdict(int)
    for line in cart_lines:
        per_vendor_subtotal[line.vendor_id] += line_total_ngwee(line.qty, line.unit_price_ngwee)
    delivery_by_vendor = {group.vendor_id: group.delivery_fee_ngwee for group in vendor_groups}
    vendor_order_totals = {
        vendor_id: subtotal + delivery_by_vendor.get(vendor_id, 0)
        for vendor_id, subtotal in per_vendor_subtotal.items()
    }
    enforce_first_order_caps_for_vendors(service, vendor_order_totals)

    coupon_plan = _coupon_plan(
        service,
        group=group,
        customer_id=current_user.id,
        cart_lines=cart_lines,
        delivery_fee_ngwee=sum(delivery_by_vendor.values()),
    )
    is_gift = _checkout_is_gift(service, body.session_id)

    result = create_orders_atomic(
        client=service.client,
        customer_id=current_user.id,
        session_id=body.session_id,
        idempotency_key=body.idempotency_key,
        payment_method=body.method,
        cart_lines=cart_lines,
        vendor_groups=vendor_groups,
        address_id=body.address_id,
        coupon=coupon_plan,
        is_gift=is_gift,
        ticket_order=ticket_order,
    )

    # Fire-and-forget funnel event (order_placed); server operational, consent-independent.
    # Idempotent per (checkout_group_id, stage); marks the session as converted.
    emit_order_placed_funnel(
        checkout_group_id=body.session_id,
        customer_id=current_user.id,
        snapshot={"order_count": len(result.orders), "total_ngwee": total},
    )

    _schedule_order_created_webhooks(
        background_tasks,
        service=service,
        result=result,
        customer_id=current_user.id,
        settings=settings,
    )

    return _to_response(result)
