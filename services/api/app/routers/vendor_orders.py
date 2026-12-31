from __future__ import annotations

import logging
from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, require_role
from app.core.ratelimit_policies import enforce_registered_policy
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.branches.context import scope_owner_vendor_query
from app.services.listings.variants import snapshot_options
from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.notifications.whatsapp_guard import whatsapp_send_enabled
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.delivered_email import STATUS_CHANGE_EVENT
from app.services.orders.events import emit_order_lifecycle
from app.services.orders.refund_owed_alert import alert_refund_owed
from app.services.orders.state import (
    AUTO_CONFIRM_NOTE,
    PREPAID_PAYMENT_REQUIRED_EVENTS,
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    OrderStatus,
    OrderTransitionError,
    resolve_transition,
    transition_order,
)
from app.services.pickup import issue_pickup_tokens
from app.services.pickup.notify import PIN_PLACEHOLDER_DETAILS, PIN_REF_KEY, build_pin_ref
from app.services.refunds.destination import resolve_operator_refund_destination
from app.services.refunds.execute import execute_refund
from fastapi import APIRouter, Depends
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/vendor/orders",
    tags=["vendor-orders"],
    dependencies=[Depends(enforce_registered_policy)],
)
VendorActionName = Literal[
    "confirm", "reject", "pack", "ship", "ready_for_pickup", "ready_for_collection"
]

ACTION_EVENT_MAP: dict[VendorActionName, OrderEvent] = {
    "confirm": OrderEvent.CONFIRM,
    "reject": OrderEvent.REJECT,
    "pack": OrderEvent.START_PROCESSING,
    "ship": OrderEvent.SHIP,
    "ready_for_pickup": OrderEvent.READY_FOR_PICKUP,
    "ready_for_collection": OrderEvent.READY_FOR_COLLECTION,
}

STATUS_NOTIFICATION_TEMPLATE = "order_status_changed"
# Written by the admin dispatch action (admin_orders._build_dispatch_note).
DISPATCH_NOTE_PREFIX = "[dispatch] "
REFUND_NOTIFICATION_TEMPLATE = "order_refund_required"


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class RejectRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=2000)


class ShipRequest(StrictModel):
    tracking_note: str = Field(min_length=1, max_length=2000)


class OrderItemVariantOption(StrictModel):
    group: str
    value: str


class OrderItemSummary(StrictModel):
    id: str
    #: ``None`` when nothing resolves; the UI renders its translated fallback label.
    title: str | None = None
    qty: int
    unit_price_ngwee: int
    #: Chosen colour/size, from the immutable order-line snapshot.
    variant_options: list[OrderItemVariantOption] = Field(default_factory=list)
    variant_sku: str | None = None


class OrderEventSummary(StrictModel):
    id: str
    from_status: str | None
    to_status: str
    note: str | None
    created_at: str
    actor: str | None


class OrderDetailResponse(StrictModel):
    id: str
    status: str
    fulfilment: str
    cod: bool
    paid: bool
    delivery_fee_ngwee: int
    created_at: str
    customer_id: str
    #: Cash orders only: the number the shop or rider calls before dispatch (own shop only).
    customer_phone: str | None = None
    #: Cash order whose phone confirmation is not recorded yet: it cannot be marked sent.
    cash_phone_confirm_pending: bool = False
    items: list[OrderItemSummary]
    timeline: list[OrderEventSummary]
    available_actions: list[VendorActionName]


class OrderActionResponse(StrictModel):
    order_id: str
    from_status: str
    to_status: str
    event: str
    available_actions: list[VendorActionName]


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
    service_client: _ServiceRoleClient,
    owner_user_id: str,
    order_vendor_id: str | None = None,
) -> dict[str, Any]:
    """Return the owner's shop that is acting on a vendor order.

    An owner of several shops that sends no ``X-Vendor-Branch`` header matches more than
    one ``vendors`` row, so ``maybe_single()`` raised a postgrest 406 and the request
    ended as a 500. Read the rows instead and, when the order's shop is one of them, act
    as that shop. Without a header and without a matching shop the caller gets a clear
    400 asking for the shop to be picked; the ownership check on the order is unchanged.
    """
    response = scope_owner_vendor_query(
        service_client.client.table("vendors")
        .select("id, owner_user_id, status, archetype, business_archetype")
        .eq("owner_user_id", owner_user_id)
    ).execute()
    rows = _rows(response)
    if not rows:
        raise AppError(
            code="forbidden",
            message="Authenticated user does not own a vendor profile",
            http_status=403,
            details={"message_key": "vendor.errors.not_found"},
        )
    if len(rows) == 1:
        return rows[0]
    if order_vendor_id is not None:
        for row in rows:
            if str(row.get("id")) == order_vendor_id:
                return row
        # None of the owner's shops matches: _assert_vendor_owns_order answers 403.
        return rows[0]
    raise AppError(
        code="validation_error",
        message="Choose which shop you are acting for",
        http_status=400,
        details={"message_key": "vendor.errors.branch_required"},
    )


def _gift_recipient_for_order(
    service_client: _ServiceRoleClient, order_id: str
) -> dict[str, Any] | None:
    """Recipient of a gift order (None for ordinary orders or redacted gifts)."""
    order = _single_row(
        service_client.client.table("orders")
        .select("checkout_group_id, is_gift, vendor_id")
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    if order is None or not order.get("is_gift"):
        return None
    gift = _single_row(
        service_client.client.table("gift_details")
        .select("recipient_name, recipient_phone, redacted_at")
        .eq("checkout_group_id", str(order["checkout_group_id"]))
        .maybe_single()
        .execute()
    )
    if gift is None or gift.get("redacted_at") or not gift.get("recipient_phone"):
        return None
    vendor = _single_row(
        service_client.client.table("vendors")
        .select("display_name")
        .eq("id", str(order["vendor_id"]))
        .maybe_single()
        .execute()
    )
    return {
        "recipient_name": str(gift["recipient_name"]),
        "recipient_phone": str(gift["recipient_phone"]),
        "shop_name": str(vendor.get("display_name") or "Convergeo") if vendor else "Convergeo",
    }


def _enqueue_gift_pickup_pin(
    service_client: _ServiceRoleClient,
    *,
    order_id: str,
    gift: dict[str, Any],
    version: int,
) -> None:
    from app.services.notifications.dedupe import enqueue_outbox_row

    enqueue_outbox_row(
        service_client.client,
        event_type="gift_ready_pickup",
        entity_id=f"{order_id}:v{version}",
        channel="whatsapp",
        template="gift_ready_pickup",
        payload={
            "order_id": order_id,
            "to": gift["recipient_phone"],
            "phone": gift["recipient_phone"],
            "shop_name": gift["shop_name"],
            # Reference only; the dispatcher derives the PIN at send time.
            PIN_REF_KEY: build_pin_ref(order_id=order_id, version=version),
        },
    )


def _load_order_row(service_client: _ServiceRoleClient, order_id: str) -> dict[str, Any]:
    response = (
        service_client.client.table("orders")
        .select(
            "id, checkout_group_id, vendor_id, customer_id, status, fulfilment, "
            "cod, cod_phone_confirmed_at, delivery_fee_ngwee, created_at"
        )
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return row


def _assert_vendor_owns_order(*, vendor_id: str, order_row: dict[str, Any]) -> None:
    if str(order_row.get("vendor_id")) != vendor_id:
        raise AppError(
            code="forbidden",
            message="Vendor may only act on their own orders",
            http_status=403,
            details={"message_key": "vendor.orders.errors.forbidden"},
        )


def _order_has_successful_payment(
    service_client: _ServiceRoleClient,
    checkout_group_id: str,
) -> bool:
    response = (
        service_client.client.table("payments")
        .select("id")
        .eq("checkout_group_id", checkout_group_id)
        .eq("status", "success")
        .limit(1)
        .execute()
    )
    return bool(_rows(response))


def _is_paid_order(service_client: _ServiceRoleClient, order_row: dict[str, Any]) -> bool:
    if bool(order_row.get("cod")):
        return False
    checkout_group_id = str(order_row["checkout_group_id"])
    return _order_has_successful_payment(service_client, checkout_group_id)


def order_is_vendor_self_delivery(order_id: str) -> bool:
    result = run_sql_script(
        "SELECT (delivery_funding = 'vendor_self')::text FROM public.orders "
        f"WHERE id = {sql_literal(order_id)}::uuid;"
    )
    return bool(result.ok and result.rows and result.rows[0] in {"t", "true"})


def courier_dispatch_owns_shipping(order_id: str | None = None) -> bool:
    """True when Convergeo courier dispatch, not the vendor, ships delivery orders.

    The ``courier_dispatch`` flag puts every delivery order on the platform's
    dispatch board, and an order with an in-flight dispatch is being carried by a
    courier. In both cases a vendor ``ship`` would be a second shipping path: the
    order would leave the board (``create_dispatch`` refuses ``shipped``) with no
    handover code, and the courier's ``picked_up`` could no longer ship it.
    """
    from app.services.dispatch.service import is_courier_dispatch_enabled

    if order_id is not None and order_is_vendor_self_delivery(order_id):
        # The vendor promised free delivery with its own rider (or Yango):
        # the vendor ships it, never the platform courier.
        return False
    if is_courier_dispatch_enabled():
        return True
    if order_id is None:
        return False
    result = run_sql_script(
        "SELECT count(*)::text FROM public.dispatch_requests "
        f"WHERE order_id = {sql_literal(order_id)}::uuid "
        "AND status IN ('requested', 'accepted', 'picked_up');"
    )
    return bool(result.ok and result.rows and result.rows[0] != "0")


def _available_vendor_actions(
    *,
    status: str,
    fulfilment: str,
    paid: bool = True,
    cod: bool = False,
    courier_dispatch: bool = False,
) -> list[VendorActionName]:
    actions: list[VendorActionName] = []
    prepaid_unpaid = (not cod) and (not paid)
    for action_name, event in ACTION_EVENT_MAP.items():
        if prepaid_unpaid and event in PREPAID_PAYMENT_REQUIRED_EVENTS:
            continue
        if courier_dispatch and event == OrderEvent.SHIP:
            continue
        result = resolve_transition(
            from_status=OrderStatus(status),
            event=event,
            actor_role=ActorRole.VENDOR,
            fulfilment=fulfilment,  # type: ignore[arg-type]
        )
        if result.permitted:
            actions.append(action_name)
    return actions


def _variant_snapshot_of(row: dict[str, Any]) -> Any:
    link = row.get("order_item_products")
    if isinstance(link, list):
        link = link[0] if link else None
    return link.get("variant_snapshot") if isinstance(link, dict) else None


def _load_order_items(service_client: _ServiceRoleClient, order_id: str) -> list[OrderItemSummary]:
    response = (
        service_client.client.table("order_items")
        .select("id, qty, unit_price_ngwee, title_snapshot, order_item_products(variant_snapshot)")
        .eq("order_id", order_id)
        .execute()
    )
    items: list[OrderItemSummary] = []
    rows = _rows(response)
    resolved = resolve_missing_titles(service_client.client, rows)
    for row in rows:
        snapshot = _variant_snapshot_of(row)
        sku = snapshot.get("sku") if isinstance(snapshot, dict) else None
        items.append(
            OrderItemSummary(
                id=str(row["id"]),
                title=display_title(row, resolved),
                qty=int(row["qty"]),
                unit_price_ngwee=int(row["unit_price_ngwee"]),
                variant_options=[
                    OrderItemVariantOption(group=option["group"], value=option["value"])
                    for option in snapshot_options(snapshot)
                ],
                variant_sku=str(sku) if isinstance(sku, str) and sku else None,
            )
        )
    return items


def _visible_note(
    *, actor: str | None, to_status: str, note: str | None, participants: set[str]
) -> str | None:
    """The part of an event note the shop may read; anything unrecognised is hidden."""
    if note is None or actor in participants or note.startswith(DISPATCH_NOTE_PREFIX):
        return note
    if actor != SYSTEM_ACTOR_ID:
        return None
    # On completion the shop only needs the automatic note.
    if to_status == "completed" and note != AUTO_CONFIRM_NOTE:
        return None
    return note


def _load_order_timeline(
    service_client: _ServiceRoleClient,
    order_id: str,
    *,
    viewer_id: str,
    customer_id: str,
) -> list[OrderEventSummary]:
    """The shop's order history.

    The shop sees its own notes, the customer's and automatic ones, plus the courier and
    tracking note. Other people's notes are for staff, and other people are not identified.
    """
    response = (
        service_client.client.table("order_events")
        .select("id, from_status, to_status, note, created_at, actor")
        .eq("order_id", order_id)
        .order("created_at", desc=False)
        .execute()
    )
    rows = _rows(response)
    participants = {viewer_id, customer_id}
    timeline: list[OrderEventSummary] = []
    for row in rows:
        actor = str(row["actor"]) if row.get("actor") else None
        timeline.append(
            OrderEventSummary(
                id=str(row["id"]),
                from_status=str(row["from_status"]) if row.get("from_status") else None,
                to_status=str(row["to_status"]),
                note=_visible_note(
                    actor=actor,
                    to_status=str(row["to_status"]),
                    note=str(row["note"]) if row.get("note") else None,
                    participants=participants,
                ),
                created_at=str(row["created_at"]),
                actor=actor if actor in participants | {SYSTEM_ACTOR_ID} else None,
            )
        )
    return timeline


def _enqueue_status_notification(
    service_client: _ServiceRoleClient,
    *,
    order_id: str,
    customer_id: str,
    from_status: str,
    to_status: str,
    note: str,
    fulfilment: str,
    channel: str = "whatsapp",
) -> None:
    enqueue_outbox_row(
        service_client.client,
        event_type=STATUS_CHANGE_EVENT,
        # Include the destination status so each transition is its own outbox row.
        # Keyed on order_id alone, only the FIRST status change ever notified the
        # customer — every later transition (confirmed/shipped/delivered) collided
        # on the same dedupe_key and was dropped.
        entity_id=f"{order_id}:{to_status}",
        channel=channel,
        template=STATUS_NOTIFICATION_TEMPLATE,
        payload={
            "order_id": order_id,
            "customer_id": customer_id,
            "from_status": from_status,
            "to_status": to_status,
            "fulfilment": fulfilment,
            "note": note,
        },
    )


def _enqueue_refund_notification(
    service_client: _ServiceRoleClient,
    *,
    order_id: str,
    customer_id: str,
    reason: str,
) -> None:
    enqueue_outbox_row(
        service_client.client,
        event_type="order-refund-required",
        entity_id=order_id,
        channel="whatsapp",
        template=REFUND_NOTIFICATION_TEMPLATE,
        payload={
            "order_id": order_id,
            "customer_id": customer_id,
            "reason": reason,
        },
    )


def _vendor_reject_refund_key(order_id: str) -> str:
    return f"vendor-reject-{order_id}"


def _start_vendor_reject_refund(
    service_client: _ServiceRoleClient,
    *,
    order_id: str,
    alert: str = "vendor_reject_refund_pending",
) -> bool:
    """Create the full refund for a paid order the vendor just rejected.

    The refund goes ONLY to the number that paid (``resolve_operator_refund_destination``
    with no requested number). The order is already cancelled, so a failure here
    (payouts switched off, no verified number, provider outage) must not undo the
    reject: it is logged as a ``vendor_reject_refund_pending`` alert and the refund is
    left for support to retry. The idempotency key makes any retry safe.
    """
    try:
        number, rail = resolve_operator_refund_destination(
            service_client, order_id=order_id, requested_momo=None
        )
        execute_refund(
            service_client=service_client,  # type: ignore[arg-type]
            order_id=order_id,
            lane=1,
            customer_rail=rail,
            customer_momo=number,
            idempotency_key=_vendor_reject_refund_key(order_id),
        )
    except Exception as exc:
        logger.error(
            "vendor reject refund not created; support must retry",
            extra={
                "alert": alert,
                "order_id": order_id,
                "error_code": getattr(exc, "code", type(exc).__name__),
            },
        )
        # Tell finance the buyer is owed money (email only; the refund is paid by hand).
        alert_refund_owed(service_client, order_id=order_id)
        return False
    return True


def _load_cod_customer_phone(
    service_client: _ServiceRoleClient, order_row: dict[str, Any]
) -> str | None:
    """Cash orders only: the buyer's call number.

    The phone typed at checkout for this order wins; the profile phone is the fallback.

    Callers have already checked that the order belongs to the requesting shop; a prepaid
    order never exposes a phone here.
    """
    if not bool(order_row.get("cod")):
        return None
    # Data minimisation: once the order is over, the shop no longer needs the number.
    if str(order_row.get("status")) in {"completed", "cancelled"}:
        return None
    group_id = order_row.get("checkout_group_id")
    if isinstance(group_id, str):
        group = _single_row(
            service_client.client.table("checkout_groups")
            .select("contact_phone")
            .eq("id", group_id)
            .maybe_single()
            .execute()
        )
        phone = (group or {}).get("contact_phone")
        if isinstance(phone, str) and phone.strip():
            return phone.strip()
    customer_id = order_row.get("customer_id")
    if isinstance(customer_id, str):
        profile = _single_row(
            service_client.client.table("profiles")
            .select("phone")
            .eq("id", customer_id)
            .maybe_single()
            .execute()
        )
        phone = (profile or {}).get("phone")
        if isinstance(phone, str) and phone.strip():
            return phone.strip()
    return None


def _build_order_detail(
    service_client: _ServiceRoleClient,
    order_row: dict[str, Any],
    *,
    viewer_id: str,
) -> OrderDetailResponse:
    order_id = str(order_row["id"])
    status = str(order_row["status"])
    fulfilment = str(order_row["fulfilment"])
    paid = _is_paid_order(service_client, order_row)
    cod = bool(order_row.get("cod"))
    return OrderDetailResponse(
        id=order_id,
        status=status,
        fulfilment=fulfilment,
        cod=cod,
        paid=paid,
        delivery_fee_ngwee=int(order_row.get("delivery_fee_ngwee") or 0),
        created_at=str(order_row["created_at"]),
        customer_id=str(order_row["customer_id"]),
        customer_phone=_load_cod_customer_phone(service_client, order_row),
        cash_phone_confirm_pending=cod and not order_row.get("cod_phone_confirmed_at"),
        items=_load_order_items(service_client, order_id),
        timeline=_load_order_timeline(
            service_client,
            order_id,
            viewer_id=viewer_id,
            customer_id=str(order_row["customer_id"]),
        ),
        available_actions=_available_vendor_actions(
            status=status,
            fulfilment=fulfilment,
            paid=paid,
            cod=cod,
            courier_dispatch=fulfilment == "delivery" and courier_dispatch_owns_shipping(order_id),
        ),
    )


def _queue_action_notices(
    service_client: _ServiceRoleClient,
    *,
    order_id: str,
    customer_id: str,
    vendor_id: str | None,
    from_status: str,
    to_status: str,
    note: str,
    fulfilment: str,
    refund_path: bool,
) -> None:
    """Queue the buyer's messages for a saved order change. Never raises.

    Each message is tried on its own, so one that fails does not take the other with it.
    """

    def _status_notice() -> None:
        if to_status in {"confirmed", "cancelled"}:
            # These two have their own customer message (order_confirmed, order_cancelled),
            # queued when the change is saved. A second "status changed" row would reach the
            # buyer by email as a repeat of the same change.
            return
        if to_status == "ready" and fulfilment == "pickup":
            # Pickup "ready" has its own message (order_ready_pickup, with the pickup code),
            # queued when the change is saved: a second row would tell the buyer twice.
            return
        shop_delivers = (
            to_status == "shipped"
            and fulfilment == "delivery"
            and not courier_dispatch_owns_shipping(order_id)
        )
        if shop_delivers and whatsapp_send_enabled():
            # Email first. If that insert fails, the WhatsApp row is still queued WITHOUT
            # "whatsapp_only", so its own email fallback can carry the message: both are
            # never lost together.
            email_queued = True
            try:
                _enqueue_status_notification(
                    service_client,
                    order_id=order_id,
                    customer_id=customer_id,
                    from_status=from_status,
                    to_status=to_status,
                    note=note,
                    fulfilment=fulfilment,
                    channel="email",
                )
            except Exception as exc:
                email_queued = False
                logger.error(
                    "shop ship email not queued",
                    extra={
                        "alert": "vendor_order_shop_ship_email_not_queued",
                        "order_id": order_id,
                        "error_type": type(exc).__name__,
                    },
                )
            order_row: dict[str, Any] = {"id": order_id, "customer_id": customer_id}
            if vendor_id:
                order_row["vendor_id"] = vendor_id
            extra: dict[str, Any] = {"tracking_info": "The shop is bringing your order"}
            if email_queued:
                extra["whatsapp_only"] = True
            try:
                emit_order_lifecycle(
                    service_client.client,
                    event="order_shipped",
                    order_row=order_row,
                    extra=extra,
                )
            except Exception as exc:
                # Type only: lifecycle enqueue can quote the refused row.
                logger.error(
                    "shop ship whatsapp lifecycle row not queued",
                    extra={
                        "alert": "vendor_order_shop_ship_whatsapp_not_queued",
                        "order_id": order_id,
                        "error_type": type(exc).__name__,
                    },
                )
            return
        _enqueue_status_notification(
            service_client,
            order_id=order_id,
            customer_id=customer_id,
            from_status=from_status,
            to_status=to_status,
            note=note,
            fulfilment=fulfilment,
        )

    def _refund_notice() -> None:
        _enqueue_refund_notification(
            service_client,
            order_id=order_id,
            customer_id=customer_id,
            reason=note,
        )

    notices = [("status", _status_notice)]
    if refund_path:
        notices.append(("refund", _refund_notice))
    for name, queue_notice in notices:
        try:
            queue_notice()
        except Exception as exc:
            # Type only: a database error can quote the row it refused.
            logger.error(
                "order notice not queued after the order change was saved",
                extra={
                    "alert": "vendor_order_notice_not_queued",
                    "order_id": order_id,
                    "notice": name,
                    "error_type": type(exc).__name__,
                },
            )


def _execute_vendor_action(
    *,
    service_client: _ServiceRoleClient,
    vendor_id: str,
    actor_user_id: str,
    order_row: dict[str, Any],
    event: OrderEvent,
    note: str,
) -> OrderActionResponse:
    order_id = str(order_row["id"])
    from_status = str(order_row["status"])
    fulfilment = str(order_row["fulfilment"])
    customer_id = str(order_row["customer_id"])

    paid = _is_paid_order(service_client, order_row)
    cod = bool(order_row.get("cod"))
    refund_path = event == OrderEvent.REJECT and paid

    try:
        outcome = transition_order(
            order_id=order_id,
            event=event,
            actor_role=ActorRole.VENDOR,
            actor_id=actor_user_id,
            note=note,
            refund_path=refund_path,
        )
    except OrderTransitionError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            http_status=exc.http_status,
            details=exc.details,
        ) from exc

    # The order change is saved and cannot be retried (a second tap gets a 409), so the
    # buyer's refund starts first and a notice that cannot be queued never stops it.
    if refund_path:
        _start_vendor_reject_refund(service_client, order_id=order_id)
    _queue_action_notices(
        service_client,
        order_id=order_id,
        customer_id=customer_id,
        vendor_id=str(order_row["vendor_id"]) if order_row.get("vendor_id") else None,
        from_status=from_status,
        to_status=outcome.to_status.value,
        note=note,
        fulfilment=fulfilment,
        refund_path=refund_path,
    )

    return OrderActionResponse(
        order_id=order_id,
        from_status=outcome.from_status.value,
        to_status=outcome.to_status.value,
        event=outcome.event.value,
        available_actions=_available_vendor_actions(
            status=outcome.to_status.value,
            fulfilment=fulfilment,
            paid=paid,
            cod=cod,
            courier_dispatch=fulfilment == "delivery" and courier_dispatch_owns_shipping(order_id),
        ),
    )


def _announce_ready_for_pickup(
    service_client: _ServiceRoleClient, *, order_row: dict[str, Any]
) -> None:
    """Mint the pickup QR + PIN and tell the buyer (or gift recipient)."""
    order_id = str(order_row["id"])
    # Order is now `ready`. For pickup fulfilment, mint the QR + PIN and notify
    # the customer. Never fail the (already-committed) transition on issuance or
    # notification problems — log and move on.
    if str(order_row.get("fulfilment")) == "pickup":
        try:
            issue_result = issue_pickup_tokens(order_id=order_id)
            gift = _gift_recipient_for_order(service_client, order_id)
            if gift is not None:
                # Gift: the RECIPIENT collects, so only they get the PIN. The
                # payer (customer of record) is told it was sent, never the PIN.
                _enqueue_gift_pickup_pin(
                    service_client,
                    order_id=order_id,
                    gift=gift,
                    version=issue_result.token_version,
                )
                emit_order_lifecycle(
                    service_client.client,
                    event="order_ready_pickup",
                    order_row=order_row,
                    extra={"pickup_details": f"PIN sent to {gift['recipient_name']}"},
                )
            else:
                emit_order_lifecycle(
                    service_client.client,
                    event="order_ready_pickup",
                    order_row=order_row,
                    # `pickup_details` is the template's dynamic slot ({{2}}); it MUST be
                    # present or the WhatsApp render raises. The PIN itself is never put
                    # in the outbox: only a reference, resolved by the dispatcher at send
                    # time. The QR token is never sent (customer order page only).
                    extra={
                        "pickup_details": PIN_PLACEHOLDER_DETAILS,
                        PIN_REF_KEY: build_pin_ref(
                            order_id=order_id, version=issue_result.token_version
                        ),
                    },
                )
        except Exception as exc:
            # Type only: a failed gift-PIN insert can quote the recipient's phone.
            logger.warning(
                "Pickup token issuance / notification failed after ready transition",
                extra={"order_id": order_id, "error_type": type(exc).__name__},
            )
            # The pickup message could not be queued, and the generic "ready" row is skipped
            # for pickup orders: send the plain ready email so the buyer still hears (no code).
            try:
                _enqueue_status_notification(
                    service_client,
                    order_id=order_id,
                    customer_id=str(order_row["customer_id"]),
                    from_status="processing",
                    to_status="ready",
                    note="",
                    fulfilment="pickup",
                    channel="email",
                )
            except Exception as inner:
                logger.error(
                    "pickup ready email not queued",
                    extra={
                        "alert": "vendor_order_pickup_ready_not_queued",
                        "order_id": order_id,
                        "error_type": type(inner).__name__,
                    },
                )


@router.get("/{order_id}", response_model=OrderDetailResponse)
def get_vendor_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderDetailResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return _build_order_detail(service_client, order_row, viewer_id=current_user.id)


@router.post("/{order_id}/confirm", response_model=OrderActionResponse)
def confirm_vendor_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.CONFIRM,
        note="Order confirmed by vendor",
    )


@router.post("/{order_id}/reject", response_model=OrderActionResponse)
def reject_vendor_order(
    order_id: str,
    body: RejectRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.REJECT,
        note=body.reason.strip(),
    )


@router.post("/{order_id}/pack", response_model=OrderActionResponse)
def pack_vendor_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.START_PROCESSING,
        note="Order processing started",
    )


@router.post("/{order_id}/ship", response_model=OrderActionResponse)
def ship_vendor_order(
    order_id: str,
    body: ShipRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    if str(order_row.get("fulfilment")) == "delivery" and courier_dispatch_owns_shipping(
        str(order_row["id"])
    ):
        raise AppError(
            code="orders.courier_dispatch_ships",
            message="Convergeo courier dispatch ships this order; hand the parcel to the rider",
            http_status=409,
            details={"message_key": "vendor.orders.courierDispatchShips"},
        )
    return _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.SHIP,
        note=body.tracking_note.strip(),
    )


@router.post("/{order_id}/ready-for-collection", response_model=OrderActionResponse)
def ready_for_collection_vendor_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    """Delivery order: parcel sealed and waiting at the branch for the rider."""
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    return _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.READY_FOR_COLLECTION,
        note="Order ready for courier collection",
    )


@router.post("/{order_id}/ready-for-pickup", response_model=OrderActionResponse)
def ready_for_pickup_vendor_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(require_role("vendor"))],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderActionResponse:
    order_row = _load_order_row(service_client, order_id)
    vendor = _load_vendor_for_owner(
        service_client, current_user.id, order_vendor_id=str(order_row.get("vendor_id"))
    )
    _assert_vendor_owns_order(vendor_id=str(vendor["id"]), order_row=order_row)
    action = _execute_vendor_action(
        service_client=service_client,
        vendor_id=str(vendor["id"]),
        actor_user_id=current_user.id,
        order_row=order_row,
        event=OrderEvent.READY_FOR_PICKUP,
        note="Order ready for pickup",
    )

    _announce_ready_for_pickup(service_client, order_row=order_row)

    return action


_CHAT_ACTION_NOTES: dict[VendorActionName, str] = {
    "confirm": "Order confirmed by vendor",
    "pack": "Order processing started",
    "ready_for_pickup": "Order ready for pickup",
    "ready_for_collection": "Order ready for courier collection",
}


def run_vendor_order_action(
    service_client: _ServiceRoleClient,
    *,
    vendor_id: str,
    actor_user_id: str,
    order_id: str,
    action: VendorActionName,
) -> OrderActionResponse:
    """A route-equivalent vendor step for callers without an HTTP request (WhatsApp).

    Same ownership check, payment rules, customer notices and pickup PIN as the
    app routes. Reject and ship are not offered: they need typed input, and
    rejecting can start a refund.
    """
    note = _CHAT_ACTION_NOTES.get(action)
    if note is None:
        raise AppError(code="validation_error", message="Unsupported action", http_status=422)
    order_row = _load_order_row(service_client, order_id)
    _assert_vendor_owns_order(vendor_id=vendor_id, order_row=order_row)
    response = _execute_vendor_action(
        service_client=service_client,
        vendor_id=vendor_id,
        actor_user_id=actor_user_id,
        order_row=order_row,
        event=ACTION_EVENT_MAP[action],
        note=note,
    )
    if action == "ready_for_pickup" and str(order_row.get("fulfilment")) == "pickup":
        _announce_ready_for_pickup(service_client, order_row=order_row)
    return response
