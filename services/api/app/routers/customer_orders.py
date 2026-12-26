from __future__ import annotations

from typing import Annotated, Any, Literal, Protocol

from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.schemas.base import NgweeInt, StrictModel
from app.services.listings.variants import snapshot_options
from app.services.order_item_titles import display_title, resolve_missing_titles
from app.services.orders.unpaid_window import (
    load_window_minutes,
    only_products,
    pay_by,
    pay_later_on,
)
from app.services.pickup.tokens import (
    QR_ROTATE_SECONDS,
    derive_pin,
    sign_rotating_pickup_qr_token,
    verify_pin,
)
from app.services.refunds.constants import AWAITING_PROVIDER_STATUSES
from fastapi import APIRouter, Depends
from pydantic import Field

router = APIRouter(prefix="/account/orders", tags=["customer-orders"])

TimelineStepKey = Literal[
    "placed",
    "payment_held",
    "payment_cod",
    "confirmed",
    "processing",
    "ready",
    "shipped",
    "delivered",
    "completed",
    "cancelled",
    "refunded",
]

TimelineStepState = Literal["completed", "current", "upcoming", "skipped"]

EscrowCopyKey = Literal["held", "released", "refunded", "cod", "none"]

PICKUP_PATH: tuple[str, ...] = (
    "placed",
    "payment",
    "confirmed",
    "processing",
    "ready",
    "delivered",
    "completed",
)

DELIVERY_PATH: tuple[str, ...] = (
    "placed",
    "payment",
    "confirmed",
    "processing",
    # Packed and waiting at the shop. "On the way" is `shipped`, after pickup.
    "ready",
    "shipped",
    "delivered",
    "completed",
)

STATUS_RANK: dict[str, int] = {
    "placed": 0,
    "confirmed": 1,
    "processing": 2,
    "ready": 3,
    "shipped": 4,
    "delivered": 5,
    "completed": 6,
    "cancelled": -1,
}


class _ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class OrderItemVariantOption(StrictModel):
    group: str
    value: str


class OrderItemSummary(StrictModel):
    id: str
    #: ``None`` when nothing resolves; the UI renders its translated fallback label.
    title: str | None = None
    qty: int
    unit_price_ngwee: NgweeInt
    #: Chosen colour/size, from the immutable order-line snapshot.
    variant_options: list[OrderItemVariantOption] = Field(default_factory=list)
    variant_sku: str | None = None


class TimelineStepOut(StrictModel):
    step_key: TimelineStepKey
    state: TimelineStepState
    occurred_at: str | None = None
    escrow_copy_key: EscrowCopyKey = "none"


class PickupCredentialsOut(StrictModel):
    qr_token: str | None = None
    pin: str | None = None
    stub: bool = True
    #: Gift orders: the PIN went to the recipient's phone and is never shown to the payer.
    sent_to_recipient: bool = False
    #: Seconds after which the client must fetch a fresh qr_token (old ones stop verifying).
    qr_rotate_seconds: int = QR_ROTATE_SECONDS


class InvoiceLinkOut(StrictModel):
    invoice_id: str | None = None
    download_url: str | None = None
    stub: bool = True


class OrderSummaryOut(StrictModel):
    id: str
    vendor_id: str
    vendor_name: str
    status: str
    fulfilment: str
    cod: bool
    paid: bool
    payment_mode: Literal["cod", "prepaid"]
    total_ngwee: NgweeInt
    item_count: int
    created_at: str
    discount_ngwee: NgweeInt = 0
    is_gift: bool = False
    #: Pay-later: a placed, unpaid prepaid order can still be paid until ``pay_by``.
    awaiting_payment: bool = False
    pay_by: str | None = None


class CheckoutGroupOut(StrictModel):
    checkout_group_id: str
    created_at: str
    total_ngwee: NgweeInt
    orders: list[OrderSummaryOut]
    #: Orders of this checkout still awaiting payment, their combined total ("Pay all")
    #: and the earliest deadline among them. ``None`` deadline when nothing is awaiting.
    awaiting_payment_count: int = 0
    awaiting_payment_total_ngwee: NgweeInt = 0
    pay_by: str | None = None


class OrderListResponse(StrictModel):
    groups: list[CheckoutGroupOut]


class OrderDetailResponse(StrictModel):
    id: str
    checkout_group_id: str
    vendor_id: str
    vendor_name: str
    status: str
    fulfilment: str
    cod: bool
    paid: bool
    payment_mode: Literal["cod", "prepaid"]
    delivery_fee_ngwee: NgweeInt
    subtotal_ngwee: NgweeInt
    total_ngwee: NgweeInt
    created_at: str
    items: list[OrderItemSummary]
    #: Coupon discount on this order's items (total_ngwee is already net of it).
    discount_ngwee: NgweeInt = 0
    is_gift: bool = False
    timeline: list[TimelineStepOut]
    pickup: PickupCredentialsOut | None = None
    invoice: InvoiceLinkOut | None = None
    related_orders: list[OrderSummaryOut]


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


def _order_discount_ngwee(order_row: dict[str, Any]) -> int:
    raw = order_row.get("coupon_discount_ngwee")
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else 0


def _payment_mode(*, cod: bool) -> Literal["cod", "prepaid"]:
    return "cod" if cod else "prepaid"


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


def _order_has_refund(service_client: _ServiceRoleClient, order_id: str) -> bool:
    """True only when Lenco confirmed the customer refund (refunds.status=completed)."""
    response = (
        service_client.client.table("refunds")
        .select("id")
        .eq("order_id", order_id)
        .eq("status", "completed")
        .limit(1)
        .execute()
    )
    return bool(_rows(response))


def _order_refund_in_progress(service_client: _ServiceRoleClient, order_id: str) -> bool:
    response = (
        service_client.client.table("refunds")
        .select("id")
        .eq("order_id", order_id)
        .in_("status", sorted(AWAITING_PROVIDER_STATUSES))
        .limit(1)
        .execute()
    )
    return bool(_rows(response))


def _load_vendor_names(
    service_client: _ServiceRoleClient,
    vendor_ids: set[str],
) -> dict[str, str]:
    if not vendor_ids:
        return {}
    response = (
        service_client.client.table("vendors")
        .select("id, display_name")
        .in_("id", sorted(vendor_ids))
        .execute()
    )
    names: dict[str, str] = {}
    for row in _rows(response):
        names[str(row["id"])] = str(row.get("display_name") or "Vendor")
    return names


def _variant_snapshot_of(row: dict[str, Any]) -> Any:
    link = row.get("order_item_products")
    if isinstance(link, list):
        link = link[0] if link else None
    return link.get("variant_snapshot") if isinstance(link, dict) else None


def _load_order_items_many(
    service_client: _ServiceRoleClient, order_ids: list[str]
) -> dict[str, list[OrderItemSummary]]:
    """Items for many orders: one items query and one title-resolution query in total."""
    grouped: dict[str, list[OrderItemSummary]] = {order_id: [] for order_id in order_ids}
    if not order_ids:
        return grouped
    response = (
        service_client.client.table("order_items")
        .select(
            "id, order_id, qty, unit_price_ngwee, title_snapshot, "
            "order_item_products(variant_snapshot)"
        )
        .in_("order_id", order_ids)
        .execute()
    )
    rows = _rows(response)
    resolved = resolve_missing_titles(service_client.client, rows)
    for row in rows:
        snapshot = _variant_snapshot_of(row)
        sku = snapshot.get("sku") if isinstance(snapshot, dict) else None
        grouped.setdefault(str(row["order_id"]), []).append(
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
    return grouped


def _load_order_items(service_client: _ServiceRoleClient, order_id: str) -> list[OrderItemSummary]:
    return _load_order_items_many(service_client, [order_id])[order_id]


def _sum_items_ngwee(items: list[OrderItemSummary]) -> int:
    return sum(item.qty * item.unit_price_ngwee for item in items)


def _event_timestamps(events: list[dict[str, Any]]) -> dict[str, str]:
    timestamps: dict[str, str] = {}
    for event in events:
        to_status = str(event.get("to_status") or "")
        created_at = str(event.get("created_at") or "")
        if to_status and created_at and to_status not in timestamps:
            timestamps[to_status] = created_at
    return timestamps


def _payment_step_key(*, cod: bool) -> TimelineStepKey:
    return "payment_cod" if cod else "payment_held"


def _fulfilment_path(fulfilment: str) -> tuple[str, ...]:
    return PICKUP_PATH if fulfilment == "pickup" else DELIVERY_PATH


def _resolve_step_key(path_key: str, *, cod: bool) -> TimelineStepKey:
    if path_key == "payment":
        return _payment_step_key(cod=cod)
    return path_key  # type: ignore[return-value]


def _escrow_copy_for_step(step_key: TimelineStepKey) -> EscrowCopyKey:
    if step_key == "payment_held":
        return "held"
    if step_key == "payment_cod":
        return "cod"
    if step_key == "completed":
        return "released"
    if step_key == "refunded":
        return "refunded"
    return "none"


def _status_occurred_at(
    *,
    step_key: TimelineStepKey,
    status: str,
    event_times: dict[str, str],
    created_at: str,
) -> str | None:
    if step_key in {"payment_held", "payment_cod"}:
        return event_times.get("placed", created_at)
    if step_key == "placed":
        return event_times.get("placed", created_at)
    if step_key == "cancelled":
        return event_times.get("cancelled")
    if step_key == "refunded":
        return event_times.get("cancelled")
    status_for_step = {
        "confirmed": "confirmed",
        "processing": "processing",
        "ready": "ready",
        "shipped": "shipped",
        "delivered": "delivered",
        "completed": "completed",
    }.get(step_key)
    if status_for_step:
        return event_times.get(status_for_step)
    return None


def build_customer_timeline(
    *,
    status: str,
    fulfilment: str,
    cod: bool,
    paid: bool,
    refunded: bool,
    refund_in_progress: bool = False,
    created_at: str,
    events: list[dict[str, Any]],
) -> list[TimelineStepOut]:
    """Map order state + audit events to customer-friendly timeline steps."""
    path = _fulfilment_path(fulfilment)
    event_times = _event_timestamps(events)
    if "placed" not in event_times:
        event_times["placed"] = created_at

    cancellation_point = "placed"
    for event in reversed(events):
        if str(event.get("to_status")) == "cancelled":
            cancellation_point = str(event.get("from_status") or "placed")
            break

    current_rank = STATUS_RANK.get(status, 0)
    if status == "cancelled":
        current_rank = STATUS_RANK.get(cancellation_point, 0)

    steps: list[TimelineStepOut] = []

    for path_key in path:
        step_key = _resolve_step_key(path_key, cod=cod)
        if path_key == "payment":
            step_state: TimelineStepState
            if status == "cancelled" and current_rank < 1:
                step_state = "skipped"
            elif current_rank > 0 or paid or cod:
                step_state = "completed"
            elif status == "placed":
                step_state = "current" if not cod and not paid else "completed"
            else:
                step_state = "upcoming"
        else:
            rank = STATUS_RANK.get(path_key, 0)
            if status == "cancelled":
                if rank < current_rank:
                    step_state = "completed"
                elif rank == current_rank:
                    step_state = "current"
                else:
                    step_state = "skipped"
            elif rank < current_rank:
                step_state = "completed"
            elif rank == current_rank:
                step_state = "current"
            else:
                step_state = "upcoming"

        steps.append(
            TimelineStepOut(
                step_key=step_key,
                state=step_state,
                occurred_at=_status_occurred_at(
                    step_key=step_key,
                    status=status,
                    event_times=event_times,
                    created_at=created_at,
                ),
                escrow_copy_key=_escrow_copy_for_step(step_key),
            )
        )

    # The order exists, so "Placed" is always done. Nothing else is promoted:
    # "current" here means the latest stage reached, and the seller has not
    # confirmed yet, so no later step may claim to be live.
    placed_step = next((step for step in steps if step.step_key == "placed"), None)
    if placed_step is not None and placed_step.state == "current":
        placed_step.state = "completed"

    if status == "cancelled":
        steps.append(
            TimelineStepOut(
                step_key="cancelled",
                state="completed",
                occurred_at=event_times.get("cancelled"),
                escrow_copy_key="none",
            )
        )
        if paid or refunded or refund_in_progress:
            steps.append(
                TimelineStepOut(
                    step_key="refunded",
                    state="completed" if refunded else "current",
                    occurred_at=event_times.get("cancelled"),
                    escrow_copy_key="refunded",
                )
            )

    return steps


def _load_order_events(service_client: _ServiceRoleClient, order_id: str) -> list[dict[str, Any]]:
    response = (
        service_client.client.table("order_events")
        .select("id, from_status, to_status, note, created_at, actor")
        .eq("order_id", order_id)
        .order("created_at", desc=False)
        .execute()
    )
    return _rows(response)


def _load_order_row(service_client: _ServiceRoleClient, order_id: str) -> dict[str, Any] | None:
    response = (
        service_client.client.table("orders")
        .select(
            "id, checkout_group_id, vendor_id, customer_id, status, fulfilment, "
            "cod, delivery_fee_ngwee, created_at, coupon_discount_ngwee, is_gift"
        )
        .eq("id", order_id)
        .maybe_single()
        .execute()
    )
    return _single_row(response)


def _assert_customer_owns_order(
    order_row: dict[str, Any] | None,
    customer_id: str,
) -> dict[str, Any]:
    if order_row is None or str(order_row.get("customer_id")) != customer_id:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    return order_row


def _pay_later_window(service_client: _ServiceRoleClient) -> int | None:
    client = service_client.client
    return load_window_minutes(client) if pay_later_on(client) else None


def _charged_total_ngwee(service_client: _ServiceRoleClient, group_id: str) -> int | None:
    """The amount ``claim_payable_payment`` charges for this checkout; ``None`` if unknown."""
    try:
        rows = _rows(
            service_client.client.table("checkout_groups")
            .select("total_ngwee")
            .eq("id", group_id)
            .limit(1)
            .execute()
        )
    except Exception:
        return None
    total = rows[0].get("total_ngwee") if rows else None
    return total if isinstance(total, int) and total > 0 else None


def _whole_checkout_awaiting(
    service_client: _ServiceRoleClient, group_id: str, summaries: list[OrderSummaryOut]
) -> tuple[list[OrderSummaryOut], int]:
    """A checkout is paid as a whole, so its orders wait for payment together or not at all.

    ``claim_payable_payment`` refuses a checkout with an order that is no longer ``placed``,
    and tickets and services are never paid later. The amount to pay is the checkout's own
    total, because that is what is charged.
    """
    if not any(order.awaiting_payment for order in summaries):
        return summaries, 0
    if all(order.awaiting_payment for order in summaries) and only_products(
        service_client.client, [order.id for order in summaries]
    ):
        total = _charged_total_ngwee(service_client, group_id)
        if total is not None:
            return summaries, total
    hidden = [
        order.model_copy(update={"awaiting_payment": False, "pay_by": None}) for order in summaries
    ]
    return hidden, 0


def _build_order_summary(
    *,
    order_row: dict[str, Any],
    vendor_name: str,
    items: list[OrderItemSummary],
    paid: bool,
    window_minutes: int | None = None,
) -> OrderSummaryOut:
    subtotal = _sum_items_ngwee(items)
    delivery_fee = int(order_row.get("delivery_fee_ngwee") or 0)
    discount = _order_discount_ngwee(order_row)
    cod = bool(order_row.get("cod"))
    # ``window_minutes`` is None while pay-later is off: nothing is then shown as awaiting.
    deadline = (
        pay_by(order_row["created_at"], window_minutes).isoformat()
        if window_minutes is not None
        and str(order_row["status"]) == "placed"
        and not cod
        and not paid
        else None
    )
    return OrderSummaryOut(
        id=str(order_row["id"]),
        vendor_id=str(order_row["vendor_id"]),
        vendor_name=vendor_name,
        status=str(order_row["status"]),
        fulfilment=str(order_row["fulfilment"]),
        cod=cod,
        paid=paid,
        payment_mode=_payment_mode(cod=cod),
        total_ngwee=subtotal + delivery_fee - discount,
        item_count=sum(item.qty for item in items),
        created_at=str(order_row["created_at"]),
        discount_ngwee=discount,
        is_gift=bool(order_row.get("is_gift")),
        awaiting_payment=deadline is not None,
        pay_by=deadline,
    )


def _load_pickup_credentials(
    service_client: _ServiceRoleClient,
    order_row: dict[str, Any],
) -> PickupCredentialsOut | None:
    status = str(order_row.get("status"))
    fulfilment = str(order_row.get("fulfilment"))
    if status != "ready" or fulfilment != "pickup":
        return None
    if bool(order_row.get("is_gift")):
        # The recipient collects; the payer never sees the PIN or QR.
        return PickupCredentialsOut(stub=False, sent_to_recipient=True)

    # Issued by services.pickup.issue: the signed QR token and the PIN hash live
    # in pickup_qr_secret / pickup_pin_hash. The PIN is re-derived server-side and
    # shown only if it matches the stored hash (older random PINs stay hidden and
    # arrive by WhatsApp/SMS only).
    qr_token: str | None = None
    pin: str | None = None
    try:
        extended = (
            service_client.client.table("orders")
            .select("pickup_qr_secret, pickup_pin_hash, pickup_token_version")
            .eq("id", str(order_row["id"]))
            .maybe_single()
            .execute()
        )
        row = _single_row(extended)
        if isinstance(row, dict):
            raw_qr = row.get("pickup_qr_secret")
            raw_hash = row.get("pickup_pin_hash")
            version = int(row.get("pickup_token_version") or 0)
            # The stored static token is never shown: mint a short-lived one instead.
            if isinstance(raw_qr, str) and raw_qr.strip() and version >= 1:
                qr_token = sign_rotating_pickup_qr_token(
                    order_id=str(order_row["id"]),
                    vendor_id=str(order_row["vendor_id"]),
                    version=version,
                )
            if isinstance(raw_hash, str) and raw_hash and version >= 1:
                order_id = str(order_row["id"])
                candidate = derive_pin(order_id=order_id, version=version)
                if verify_pin(pin=candidate, order_id=order_id, pin_hash=raw_hash):
                    pin = candidate
    except Exception:
        qr_token = None
        pin = None

    return PickupCredentialsOut(
        qr_token=qr_token,
        pin=pin,
        stub=qr_token is None and pin is None,
    )


def _load_invoice_link(
    service_client: _ServiceRoleClient,
    order_id: str,
) -> InvoiceLinkOut | None:
    response = (
        service_client.client.table("invoices")
        .select("id, series, no")
        .eq("order_id", order_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    if not rows:
        return None
    invoice_id = str(rows[0]["id"])
    return InvoiceLinkOut(
        invoice_id=invoice_id,
        download_url=f"/account/orders/{order_id}/invoice",
        stub=True,
    )


def _build_order_detail(
    service_client: _ServiceRoleClient,
    order_row: dict[str, Any],
    *,
    vendor_name: str,
    related_orders: list[OrderSummaryOut],
) -> OrderDetailResponse:
    order_id = str(order_row["id"])
    items = _load_order_items(service_client, order_id)
    paid = _is_paid_order(service_client, order_row)
    refunded = _order_has_refund(service_client, order_id)
    refund_in_progress = _order_refund_in_progress(service_client, order_id)
    events = _load_order_events(service_client, order_id)
    cod = bool(order_row.get("cod"))
    subtotal = _sum_items_ngwee(items)
    delivery_fee = int(order_row.get("delivery_fee_ngwee") or 0)
    discount = _order_discount_ngwee(order_row)

    return OrderDetailResponse(
        id=order_id,
        checkout_group_id=str(order_row["checkout_group_id"]),
        vendor_id=str(order_row["vendor_id"]),
        vendor_name=vendor_name,
        status=str(order_row["status"]),
        fulfilment=str(order_row["fulfilment"]),
        cod=cod,
        paid=paid,
        payment_mode=_payment_mode(cod=cod),
        delivery_fee_ngwee=delivery_fee,
        subtotal_ngwee=subtotal,
        total_ngwee=subtotal + delivery_fee - discount,
        created_at=str(order_row["created_at"]),
        items=items,
        discount_ngwee=discount,
        is_gift=bool(order_row.get("is_gift")),
        timeline=build_customer_timeline(
            status=str(order_row["status"]),
            fulfilment=str(order_row["fulfilment"]),
            cod=cod,
            paid=paid,
            refunded=refunded,
            refund_in_progress=refund_in_progress,
            created_at=str(order_row["created_at"]),
            events=events,
        ),
        pickup=_load_pickup_credentials(service_client, order_row),
        invoice=_load_invoice_link(service_client, order_id),
        related_orders=related_orders,
    )


@router.get("", response_model=OrderListResponse)
def list_customer_orders(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderListResponse:
    response = (
        service_client.client.table("orders")
        .select(
            "id, checkout_group_id, vendor_id, customer_id, status, fulfilment, "
            "cod, delivery_fee_ngwee, created_at, coupon_discount_ngwee, is_gift"
        )
        .eq("customer_id", current_user.id)
        .order("created_at", desc=True)
        .execute()
    )
    order_rows = _rows(response)
    if not order_rows:
        return OrderListResponse(groups=[])

    vendor_ids = {str(row["vendor_id"]) for row in order_rows}
    vendor_names = _load_vendor_names(service_client, vendor_ids)

    checkout_groups: dict[str, list[dict[str, Any]]] = {}
    for row in order_rows:
        group_id = str(row["checkout_group_id"])
        checkout_groups.setdefault(group_id, []).append(row)

    items_by_order = _load_order_items_many(service_client, [str(row["id"]) for row in order_rows])
    window_minutes = _pay_later_window(service_client)
    groups: list[CheckoutGroupOut] = []
    for group_id, rows in checkout_groups.items():
        summaries: list[OrderSummaryOut] = []
        group_total = 0
        group_created_at = rows[0]["created_at"]
        for row in rows:
            items = items_by_order.get(str(row["id"]), [])
            paid = _is_paid_order(service_client, row)
            summary = _build_order_summary(
                order_row=row,
                vendor_name=vendor_names.get(str(row["vendor_id"]), "Vendor"),
                items=items,
                paid=paid,
                window_minutes=window_minutes,
            )
            summaries.append(summary)
            group_total += summary.total_ngwee
            if str(row["created_at"]) > str(group_created_at):
                group_created_at = row["created_at"]

        summaries, to_pay_ngwee = _whole_checkout_awaiting(service_client, group_id, summaries)
        awaiting = [o for o in summaries if o.awaiting_payment]
        groups.append(
            CheckoutGroupOut(
                checkout_group_id=group_id,
                created_at=str(group_created_at),
                total_ngwee=group_total,
                orders=summaries,
                awaiting_payment_count=len(awaiting),
                awaiting_payment_total_ngwee=to_pay_ngwee,
                pay_by=min((o.pay_by for o in awaiting if o.pay_by), default=None),
            )
        )

    groups.sort(key=lambda group: group.created_at, reverse=True)
    return OrderListResponse(groups=groups)


@router.get("/{order_id}", response_model=OrderDetailResponse)
def get_customer_order(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> OrderDetailResponse:
    order_row = _load_order_row(service_client, order_id)
    order_row = _assert_customer_owns_order(order_row, current_user.id)

    group_response = (
        service_client.client.table("orders")
        .select(
            "id, checkout_group_id, vendor_id, customer_id, status, fulfilment, "
            "cod, delivery_fee_ngwee, created_at, coupon_discount_ngwee, is_gift"
        )
        .eq("checkout_group_id", str(order_row["checkout_group_id"]))
        .eq("customer_id", current_user.id)
        .execute()
    )
    related_rows = _rows(group_response)
    vendor_ids = {str(row["vendor_id"]) for row in related_rows}
    vendor_names = _load_vendor_names(service_client, vendor_ids)

    window_minutes = _pay_later_window(service_client)
    related_summaries: list[OrderSummaryOut] = []
    related_items = _load_order_items_many(service_client, [str(row["id"]) for row in related_rows])
    for row in related_rows:
        items = related_items.get(str(row["id"]), [])
        paid = _is_paid_order(service_client, row)
        related_summaries.append(
            _build_order_summary(
                order_row=row,
                vendor_name=vendor_names.get(str(row["vendor_id"]), "Vendor"),
                items=items,
                paid=paid,
                window_minutes=window_minutes,
            )
        )

    related_orders, _ = _whole_checkout_awaiting(
        service_client, str(order_row["checkout_group_id"]), related_summaries
    )
    return _build_order_detail(
        service_client,
        order_row,
        vendor_name=vendor_names.get(str(order_row["vendor_id"]), "Vendor"),
        related_orders=related_orders,
    )


@router.get("/{order_id}/pickup-qr", response_model=PickupCredentialsOut)
def get_pickup_qr(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> PickupCredentialsOut:
    """Fresh short-lived pickup QR (and PIN) for the owner's ready pickup order."""
    order_row = _assert_customer_owns_order(
        _load_order_row(service_client, order_id), current_user.id
    )
    creds = _load_pickup_credentials(service_client, order_row)
    if creds is None:
        raise AppError(code="not_found", message="No pickup credentials", http_status=404)
    return creds


class GiftReceiptItemOut(StrictModel):
    title: str | None = None
    qty: int
    variant_options: list[OrderItemVariantOption] = Field(default_factory=list)


class GiftReceiptOut(StrictModel):
    """A receipt the payer can share with the recipient: no prices, ever."""

    order_id: str
    vendor_name: str
    recipient_name: str | None = None
    message: str | None = None
    fulfilment: str
    items: list[GiftReceiptItemOut]


@router.get("/{order_id}/gift-receipt", response_model=GiftReceiptOut)
def get_gift_receipt(
    order_id: str,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    service_client: Annotated[_ServiceRoleClient, Depends(get_supabase_client)],
) -> GiftReceiptOut:
    order_row = _assert_customer_owns_order(
        _load_order_row(service_client, order_id), current_user.id
    )
    if not bool(order_row.get("is_gift")):
        raise AppError(code="not_found", message="Gift receipt not found", http_status=404)
    gift = _single_row(
        service_client.client.table("gift_details")
        .select("recipient_name, message")
        .eq("checkout_group_id", str(order_row["checkout_group_id"]))
        .eq("buyer_id", current_user.id)
        .maybe_single()
        .execute()
    )
    vendor_names = _load_vendor_names(service_client, {str(order_row["vendor_id"])})
    items = _load_order_items(service_client, order_id)
    return GiftReceiptOut(
        order_id=order_id,
        vendor_name=vendor_names.get(str(order_row["vendor_id"]), "Vendor"),
        recipient_name=str(gift["recipient_name"]) if gift and gift.get("recipient_name") else None,
        message=str(gift["message"]) if gift and gift.get("message") else None,
        fulfilment=str(order_row["fulfilment"]),
        items=[
            GiftReceiptItemOut(title=item.title, qty=item.qty, variant_options=item.variant_options)
            for item in items
        ],
    )
