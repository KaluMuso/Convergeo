"""Order state machine — single authority for (status × event × actor) transitions."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from app.errors import AppError
from app.services.orders.audit import run_sql_script, sql_literal

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

# Well-known UUID for automated jobs (auto-confirm, auto-release).
SYSTEM_ACTOR_ID = "00000000-0000-0000-0000-000000000001"


class OrderStatus(StrEnum):
    PLACED = "placed"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    READY = "ready"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class OrderEvent(StrEnum):
    CONFIRM = "confirm"
    REJECT = "reject"
    CANCEL = "cancel"
    START_PROCESSING = "start_processing"
    READY_FOR_PICKUP = "ready_for_pickup"
    #: Delivery orders: the vendor sealed the parcel and it waits for the rider.
    READY_FOR_COLLECTION = "ready_for_collection"
    SHIP = "ship"
    VERIFY_PICKUP = "verify_pickup"
    MARK_DELIVERED = "mark_delivered"
    CONFIRM_RECEIVED = "confirm_received"
    AUTO_CONFIRM = "auto_confirm"
    AUTO_RELEASE = "auto_release"


class ActorRole(StrEnum):
    CUSTOMER = "customer"
    VENDOR = "vendor"
    ADMIN = "admin"
    SYSTEM = "system"


Fulfilment = Literal["delivery", "pickup"]

CANCELLATION_EVENTS = frozenset({OrderEvent.REJECT, OrderEvent.CANCEL})
# A payment attempt older than this can no longer block a customer/system cancel: the
# USSD prompt is long dead, and a late success is refunded by the late-collection
# job. Keeps an order from being stuck on a `failed` attempt that never got a verdict.
IN_FLIGHT_ATTEMPT_MAX_AGE_MINUTES = 30

# Events a restricted operator with ``logistics.manage`` may drive as ADMIN
# (courier pickup / delivery coupling, readiness on the vendor's behalf). A
# logistics cancellation is only the explicit return-to-vendor restock path.
LOGISTICS_ADMIN_EVENTS = frozenset(
    {OrderEvent.SHIP, OrderEvent.MARK_DELIVERED, OrderEvent.READY_FOR_COLLECTION}
)

# Fulfilment-progress events require a successful prepaid payment (COD exempt).
# Sellers must never pack/ship/confirm an unpaid prepaid order (PAY-01).
PREPAID_PAYMENT_REQUIRED_EVENTS = frozenset(
    {
        OrderEvent.CONFIRM,
        OrderEvent.START_PROCESSING,
        OrderEvent.READY_FOR_PICKUP,
        OrderEvent.READY_FOR_COLLECTION,
        OrderEvent.SHIP,
        OrderEvent.VERIFY_PICKUP,
        OrderEvent.MARK_DELIVERED,
        OrderEvent.CONFIRM_RECEIVED,
        OrderEvent.AUTO_CONFIRM,
        OrderEvent.AUTO_RELEASE,
    }
)


# Events that end a delivery: neither may pass an unverified buyer PIN (#1811).
_DELIVERY_PIN_EVENTS = frozenset({OrderEvent.MARK_DELIVERED, OrderEvent.AUTO_RELEASE})


# SQL-side prepaid-payment guard, derived from the same set the Python checks use so
# the two cannot drift (a stale hand-written list used to leave ready_for_pickup,
# verify_pickup, mark_delivered, confirm_received and auto_confirm unguarded).
_PREPAID_GUARD_EVENTS_SQL = ", ".join(
    sql_literal(event.value) for event in sorted(PREPAID_PAYMENT_REQUIRED_EVENTS)
)


@dataclass(frozen=True, slots=True)
class TransitionSpec:
    from_status: OrderStatus
    event: OrderEvent
    to_status: OrderStatus
    actors: frozenset[ActorRole]
    fulfilment: Fulfilment | None = None


@dataclass(frozen=True, slots=True)
class OrderSnapshot:
    id: str
    status: OrderStatus
    fulfilment: Fulfilment
    checkout_group_id: str
    cod: bool
    paid: bool
    has_collected_money: bool = False


@dataclass(frozen=True, slots=True)
class TransitionResult:
    permitted: bool
    to_status: OrderStatus | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class TransitionOutcome:
    order_id: str
    from_status: OrderStatus
    to_status: OrderStatus
    event: OrderEvent
    actor_id: str
    note: str


class OrderTransitionError(AppError):
    def __init__(
        self,
        message: str,
        *,
        from_status: str,
        event: str,
        actor_role: str,
        code: str = "order_invalid_transition",
        http_status: int = 409,
        extra_details: dict[str, Any] | None = None,
    ) -> None:
        details: dict[str, Any] = {
            "from_status": from_status,
            "event": event,
            "actor_role": actor_role,
            "message_key": "vendor.orders.errors.invalidTransition",
        }
        if extra_details:
            details.update(extra_details)
        super().__init__(
            code=code,
            message=message,
            http_status=http_status,
            details=details,
        )


class PrepaidPaymentRequiredError(OrderTransitionError):
    """Raised when fulfilment is attempted on an unpaid prepaid order."""

    def __init__(self, *, from_status: str, event: str, actor_role: str) -> None:
        super().__init__(
            "Prepaid order requires successful payment before fulfilment",
            from_status=from_status,
            event=event,
            actor_role=actor_role,
            code="order_payment_required",
            http_status=409,
            extra_details={"message_key": "vendor.orders.errors.paymentRequired"},
        )


class RefundPathRequiredError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="order_refund_path_required",
            message=("Collected money requires an authorized financial-resolution path"),
            http_status=409,
            details={"refund_path_required": True},
        )


class CodPhoneUnconfirmedError(OrderTransitionError):
    """Raised when a cash order is marked sent before its phone confirmation."""

    def __init__(self, *, from_status: str, event: str, actor_role: str) -> None:
        message_key = (
            "vendor.orders.errors.cashPhoneUnconfirmed"
            if actor_role == ActorRole.VENDOR.value
            else "admin.orders.codPhoneConfirm.required"
        )
        super().__init__(
            "Confirm this COD order by phone before it is sent",
            from_status=from_status,
            event=event,
            actor_role=actor_role,
            code="cod_phone_confirm_required",
            http_status=409,
            extra_details={"message_key": message_key},
        )


class DeliveryPinRequiredError(OrderTransitionError):
    """Raised when a delivery order is marked delivered before its buyer PIN is verified."""

    def __init__(self, *, from_status: str, event: str, actor_role: str) -> None:
        super().__init__(
            "The buyer's delivery PIN must be entered before this order is marked delivered",
            from_status=from_status,
            event=event,
            actor_role=actor_role,
            code="delivery_pin_required",
            http_status=409,
        )


class PaymentInFlightError(OrderTransitionError):
    """Raised when a customer/system cancel races a live Mobile Money attempt.

    A late MoMo success would land on a cancelled order and the money would have to
    be refunded by hand. Refuse the cancel instead; the unpaid-cancel sweeper treats
    this as "skip, retry on the next run" once the attempt resolves or expires.
    """

    def __init__(self, *, from_status: str, event: str, actor_role: str) -> None:
        super().__init__(
            "A payment attempt is still in progress for this order; try again shortly",
            from_status=from_status,
            event=event,
            actor_role=actor_role,
            code="order_payment_in_flight",
            http_status=409,
            extra_details={"payment_in_flight": True},
        )


TRANSITION_TABLE: tuple[TransitionSpec, ...] = (
    TransitionSpec(
        OrderStatus.PLACED,
        OrderEvent.CONFIRM,
        OrderStatus.CONFIRMED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.PLACED,
        OrderEvent.REJECT,
        OrderStatus.CANCELLED,
        # SYSTEM: the vendor-acceptance-deadline sweeper (internal_order_jobs) rejects
        # a paid order the vendor never acted on, then refunds the buyer.
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN, ActorRole.SYSTEM}),
    ),
    TransitionSpec(
        OrderStatus.PLACED,
        OrderEvent.CANCEL,
        OrderStatus.CANCELLED,
        # SYSTEM: the unpaid-prepaid auto-cancel sweeper (internal_order_jobs).
        frozenset({ActorRole.CUSTOMER, ActorRole.ADMIN, ActorRole.SYSTEM}),
    ),
    TransitionSpec(
        OrderStatus.CONFIRMED,
        OrderEvent.START_PROCESSING,
        OrderStatus.PROCESSING,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.CONFIRMED,
        OrderEvent.REJECT,
        OrderStatus.CANCELLED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.CONFIRMED,
        OrderEvent.CANCEL,
        OrderStatus.CANCELLED,
        frozenset({ActorRole.CUSTOMER, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.PROCESSING,
        OrderEvent.READY_FOR_PICKUP,
        OrderStatus.READY,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
        fulfilment="pickup",
    ),
    TransitionSpec(
        OrderStatus.PROCESSING,
        OrderEvent.SHIP,
        OrderStatus.SHIPPED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
        fulfilment="delivery",
    ),
    TransitionSpec(
        OrderStatus.PROCESSING,
        OrderEvent.CANCEL,
        OrderStatus.CANCELLED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.PROCESSING,
        OrderEvent.READY_FOR_COLLECTION,
        OrderStatus.READY,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
        fulfilment="delivery",
    ),
    TransitionSpec(
        OrderStatus.READY,
        OrderEvent.VERIFY_PICKUP,
        OrderStatus.DELIVERED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
        # A delivery order in `ready` waits for the courier; only a pickup
        # order may be handed over at the counter.
        fulfilment="pickup",
    ),
    TransitionSpec(
        OrderStatus.READY,
        OrderEvent.SHIP,
        OrderStatus.SHIPPED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN}),
        fulfilment="delivery",
    ),
    TransitionSpec(
        OrderStatus.READY,
        OrderEvent.CANCEL,
        OrderStatus.CANCELLED,
        frozenset({ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.SHIPPED,
        OrderEvent.MARK_DELIVERED,
        OrderStatus.DELIVERED,
        frozenset({ActorRole.VENDOR, ActorRole.ADMIN, ActorRole.SYSTEM}),
    ),
    TransitionSpec(
        OrderStatus.SHIPPED,
        OrderEvent.AUTO_RELEASE,
        OrderStatus.COMPLETED,
        frozenset({ActorRole.SYSTEM}),
    ),
    TransitionSpec(
        OrderStatus.SHIPPED,
        OrderEvent.CANCEL,
        OrderStatus.CANCELLED,
        frozenset({ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.DELIVERED,
        OrderEvent.CONFIRM_RECEIVED,
        OrderStatus.COMPLETED,
        frozenset({ActorRole.CUSTOMER, ActorRole.ADMIN}),
    ),
    TransitionSpec(
        OrderStatus.DELIVERED,
        OrderEvent.AUTO_CONFIRM,
        OrderStatus.COMPLETED,
        frozenset({ActorRole.SYSTEM}),
    ),
)

_TRANSITION_LOOKUP: dict[tuple[OrderStatus, OrderEvent], TransitionSpec] = {
    (spec.from_status, spec.event): spec for spec in TRANSITION_TABLE
}

_ALL_STATUSES = tuple(OrderStatus)
_ALL_EVENTS = tuple(OrderEvent)
_ALL_ACTORS = tuple(ActorRole)


def sql_uuid(value: str, field: str) -> str:
    if not _UUID_RE.match(value):
        raise ValueError(f"Invalid UUID for {field}")
    UUID(value)
    return f"'{value}'::uuid"


def _fetch_order_snapshot(order_id: str, *, for_update: bool = False) -> OrderSnapshot | None:
    order_sql = sql_uuid(order_id, "order_id")
    lock_clause = "FOR UPDATE" if for_update else ""
    script = f"""
SELECT
  o.id::text,
  o.status,
  o.fulfilment,
  o.checkout_group_id::text,
  o.cod::text,
  CASE
    WHEN o.cod THEN 'false'
    WHEN EXISTS (
      SELECT 1
      FROM public.payments p
      JOIN public.checkout_groups c ON c.id=p.checkout_group_id AND c.customer_id=o.customer_id
      WHERE p.checkout_group_id = o.checkout_group_id
        AND p.status = 'success'
    ) THEN 'true'
    ELSE 'false'
  END,
  public.order_has_collected_money(o.id)::text
FROM public.orders o
WHERE o.id = {order_sql}
{lock_clause};
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None
    parts = result.rows[0].split("|")
    if len(parts) != 7:
        return None
    return OrderSnapshot(
        id=parts[0],
        status=OrderStatus(parts[1]),
        fulfilment=parts[2],  # type: ignore[arg-type]
        checkout_group_id=parts[3],
        # psql -At / ::text may render boolean as t/f or true/false.
        cod=parts[4].lower() in {"t", "true", "1"},
        paid=parts[5].lower() in {"t", "true", "1"},
        has_collected_money=parts[6].lower() in {"t", "true", "1"},
    )


def is_order_paid(order: OrderSnapshot) -> bool:
    """Any collected money requires resolution; this is not full service funding."""
    return order.has_collected_money and not order.cod


def resolve_transition(
    *,
    from_status: OrderStatus,
    event: OrderEvent,
    actor_role: ActorRole,
    fulfilment: Fulfilment,
) -> TransitionResult:
    spec = _TRANSITION_LOOKUP.get((from_status, event))
    if spec is None:
        return TransitionResult(
            permitted=False,
            reason=f"No transition for {from_status.value} + {event.value}",
        )
    if actor_role not in spec.actors:
        return TransitionResult(
            permitted=False,
            reason=(
                f"Actor {actor_role.value} not permitted for {from_status.value} + {event.value}"
            ),
        )
    if spec.fulfilment is not None and spec.fulfilment != fulfilment:
        return TransitionResult(
            permitted=False,
            reason=(
                f"Event {event.value} requires fulfilment={spec.fulfilment}, order has {fulfilment}"
            ),
        )
    return TransitionResult(permitted=True, to_status=spec.to_status)


def all_matrix_cases() -> list[tuple[OrderStatus, OrderEvent, ActorRole, Fulfilment, bool]]:
    """Every (status, event, actor, fulfilment) with expected permit/reject."""
    cases: list[tuple[OrderStatus, OrderEvent, ActorRole, Fulfilment, bool]] = []
    for status in _ALL_STATUSES:
        for event in _ALL_EVENTS:
            for actor in _ALL_ACTORS:
                for fulfilment in ("delivery", "pickup"):
                    if status in (OrderStatus.COMPLETED, OrderStatus.CANCELLED):
                        expected = False
                    else:
                        result = resolve_transition(
                            from_status=status,
                            event=event,
                            actor_role=actor,
                            fulfilment=fulfilment,
                        )
                        expected = result.permitted
                    cases.append((status, event, actor, fulfilment, expected))
    return cases


def _validate_actor_id(actor_role: ActorRole, actor_id: str) -> None:
    if actor_role == ActorRole.SYSTEM:
        if actor_id != SYSTEM_ACTOR_ID:
            raise ValueError("system transitions must use SYSTEM_ACTOR_ID")
        return
    if not _UUID_RE.match(actor_id):
        raise ValueError("actor_id must be a valid UUID for non-system actors")


def _has_refund_authority(refund_path: bool, actor_role: ActorRole, event: OrderEvent) -> bool:
    """May this caller cancel an order that holds collected money?

    Admin and vendor may, on an explicit ``refund_path``. SYSTEM may only for a
    ``reject`` (the acceptance-deadline sweeper); a system ``cancel`` of paid money
    stays refused.
    """
    if not refund_path:
        return False
    if actor_role in {ActorRole.ADMIN, ActorRole.VENDOR}:
        return True
    return actor_role == ActorRole.SYSTEM and event == OrderEvent.REJECT


def check_order_transition(
    *,
    order_id: str,
    event: OrderEvent,
    actor_role: ActorRole,
    refund_path: bool = False,
    delivery_pin_override_reason: str | None = None,
    check_delivery_pin: bool = True,
) -> tuple[OrderSnapshot, OrderStatus]:
    """Validate a transition exactly as ``transition_order`` would, without writing.

    Lets a caller that must change a SECOND aggregate first (e.g. a courier
    dispatch claiming its single-use handover code) fail fast on every rule the
    order state machine would reject, before it commits anything. Returns the
    snapshot it validated against and the destination status.
    """
    snapshot = _fetch_order_snapshot(order_id)
    if snapshot is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)
    to_status = _validate_snapshot_transition(snapshot, event=event, actor_role=actor_role)
    # Read-only fail-fast mirrors of the money rules ``transition_order`` enforces
    # atomically in SQL. They can only refuse earlier; they never grant anything.
    refund_authority = _has_refund_authority(refund_path, actor_role, event)
    if (
        event in CANCELLATION_EVENTS
        and is_order_paid(snapshot)
        and not snapshot.cod
        and not refund_authority
    ):
        raise RefundPathRequiredError()
    if event in PREPAID_PAYMENT_REQUIRED_EVENTS and not snapshot.cod and not snapshot.paid:
        raise PrepaidPaymentRequiredError(
            from_status=snapshot.status.value,
            event=event.value,
            actor_role=actor_role.value,
        )
    if event == OrderEvent.SHIP and snapshot.cod and not _cod_phone_confirmed(order_id):
        raise CodPhoneUnconfirmedError(
            from_status=snapshot.status.value,
            event=event.value,
            actor_role=actor_role.value,
        )
    if delivery_pin_override_reason is not None and (
        len(delivery_pin_override_reason.strip()) < 10
        or not _reason_is_safe(delivery_pin_override_reason)
    ):
        # Same rule transition_order applies, checked BEFORE any caller commits a second
        # aggregate (a dispatch marked delivered, rider cash recorded).
        raise AppError(
            code="validation_error",
            message="A written reason of at least 10 characters is required",
            http_status=422,
        )
    if (
        event in _DELIVERY_PIN_EVENTS
        and check_delivery_pin
        and not (delivery_pin_override_reason or "").strip()
        and _delivery_pin_unverified(order_id)
    ):
        raise DeliveryPinRequiredError(
            from_status=snapshot.status.value,
            event=event.value,
            actor_role=actor_role.value,
        )
    return snapshot, to_status


def _reason_is_safe(reason: str) -> bool:
    """No control characters (a NUL byte breaks the SQL text) and no dollar-quote marker."""
    return "$order_authority$" not in reason and not any(
        ord(ch) < 32 and ch not in "\n\t\r" for ch in reason
    )


def _delivery_pin_unverified(order_id: str) -> bool:
    result = run_sql_script(
        "SELECT EXISTS (SELECT 1 FROM public.order_delivery_pins "
        f"WHERE order_id = {sql_uuid(order_id, 'order_id')} AND verified_at IS NULL)::text;"
    )
    if not result.ok or not result.rows:
        # Fail closed: if we cannot tell, treat the PIN as unverified (hold, never pay).
        return True
    return result.rows[0] in {"t", "true"}


def _cod_phone_confirmed(order_id: str) -> bool:
    result = run_sql_script(
        "SELECT (cod_phone_confirmed_at IS NOT NULL)::text FROM public.orders "
        f"WHERE id = {sql_uuid(order_id, 'order_id')};"
    )
    return bool(result.ok and result.rows and result.rows[0] in {"t", "true"})


def _validate_snapshot_transition(
    snapshot: OrderSnapshot,
    *,
    event: OrderEvent,
    actor_role: ActorRole,
) -> OrderStatus:
    resolved = resolve_transition(
        from_status=snapshot.status,
        event=event,
        actor_role=actor_role,
        fulfilment=snapshot.fulfilment,
    )
    if not resolved.permitted or resolved.to_status is None:
        raise OrderTransitionError(
            resolved.reason or "Transition not permitted",
            from_status=snapshot.status.value,
            event=event.value,
            actor_role=actor_role.value,
        )
    return resolved.to_status


def _order_authority_sql(actor_role: ActorRole, actor_sql: str, *, logistics: bool = False) -> str:
    """SQL predicate over order alias ``o``: does this actor hold authority on it.

    ``logistics`` (logistics phase 1): an ADMIN logistics event is also open to a
    restricted admin whose rbac_* role grants ``logistics.manage``.
    """
    return {
        ActorRole.CUSTOMER: f"o.customer_id = {actor_sql}",
        ActorRole.VENDOR: (
            "EXISTS (SELECT 1 FROM public.vendors v "
            f"WHERE v.id=o.vendor_id AND v.owner_user_id={actor_sql})"
        ),
        ActorRole.ADMIN: (
            f"public.has_admin_permission({actor_sql}, 'logistics.manage')"
            if logistics
            else (
                "EXISTS (SELECT 1 FROM public.user_roles ur "
                f"WHERE ur.user_id={actor_sql} AND ur.role IN ('admin','superadmin'))"
            )
        ),
        ActorRole.SYSTEM: "true",  # identity checked by callers; internal trusted caller only
    }[actor_role]


def assert_order_actor_authorized(*, order_id: str, actor_role: ActorRole, actor_id: str) -> None:
    """Read-only mirror of the authority check inside ``transition_order``.

    Lets a caller that must post a second aggregate (e.g. a ledger reversal) before
    the transition refuse an unauthorised actor first, so nothing is posted for them.
    ``transition_order`` still enforces authority atomically; this only refuses earlier.
    """
    _validate_actor_id(actor_role, actor_id)
    order_sql = sql_uuid(order_id, "order_id")
    actor_sql = sql_uuid(actor_id, "actor_id")
    result = run_sql_script(
        f"SELECT 1 FROM public.orders o WHERE o.id={order_sql} "
        f"AND ({_order_authority_sql(actor_role, actor_sql)});"
    )
    if not result.ok or not result.rows:
        raise AppError(code="forbidden", message="Order actor is not authorized", http_status=403)


def transition_order(
    *,
    order_id: str,
    event: OrderEvent,
    actor_role: ActorRole,
    actor_id: str,
    note: str,
    refund_path: bool = False,
    return_restock: bool = False,
    delivery_pin_override_reason: str | None = None,
) -> TransitionOutcome:
    """Execute a guarded order transition via service-role row-locked update.

    ``return_restock`` (logistics phase 1) is only meaningful for an ADMIN
    ``cancel`` from ``shipped`` after the shop acknowledged the returned goods:
    it primes ``app.order_return_restock`` so the stock-release trigger puts the
    stock back in the same transaction.
    """
    if return_restock and not (event == OrderEvent.CANCEL and actor_role == ActorRole.ADMIN):
        raise ValueError("return_restock applies only to an admin cancellation")
    pin_override = (delivery_pin_override_reason or "").strip()
    if delivery_pin_override_reason is not None:
        if event != OrderEvent.MARK_DELIVERED or actor_role != ActorRole.ADMIN:
            raise ValueError("a delivery PIN override is only for an admin mark_delivered")
        if len(pin_override) < 10 or not _reason_is_safe(pin_override):
            raise AppError(
                code="validation_error",
                message="A written reason of at least 10 characters is required",
                http_status=422,
            )
    _validate_actor_id(actor_role, actor_id)
    if not note.strip():
        raise AppError(
            code="validation_error",
            message="Transition note is required",
            http_status=422,
        )

    snapshot = _fetch_order_snapshot(order_id)
    if snapshot is None:
        raise AppError(code="not_found", message="Order not found", http_status=404)

    # Money rules (refund authority, prepaid payment) are enforced atomically in
    # the locked SQL below (release money design), not by a Python pre-check.
    to_status_enum = _validate_snapshot_transition(snapshot, event=event, actor_role=actor_role)

    order_sql = sql_uuid(order_id, "order_id")
    to_status = to_status_enum.value
    from_status = snapshot.status.value
    actor_sql = sql_uuid(actor_id, "actor_id")
    # Roles alone and a caller-supplied refund_path flag are not order authority.
    authority_sql = _order_authority_sql(
        actor_role,
        actor_sql,
        logistics=event in LOGISTICS_ADMIN_EVENTS
        or (return_restock and snapshot.status == OrderStatus.SHIPPED),
    )
    cancellation = event in CANCELLATION_EVENTS
    # Customer/system cancels never get to race a live payment attempt (vendor reject
    # and admin cancel keep their own financial-resolution path).
    cancel_blocked_by_inflight = event == OrderEvent.CANCEL and actor_role in {
        ActorRole.CUSTOMER,
        ActorRole.SYSTEM,
    }
    refund_authority = _has_refund_authority(refund_path, actor_role, event)
    # A cash order may not be marked sent until its phone confirmation is on record,
    # whoever sends it (shop, admin or courier). Checked on the locked row.
    cod_phone_gate_sql = (
        """  IF o.cod AND o.cod_phone_confirmed_at IS NULL THEN
    RAISE EXCEPTION 'ORDER_COD_PHONE_UNCONFIRMED';
  END IF;
"""
        if event == OrderEvent.SHIP
        else ""
    )
    # A delivery order with an unverified buyer PIN cannot become delivered (this is what
    # starts the 48h auto-confirm clock) unless an admin gives a written reason. Orders with
    # no PIN row (created before the PIN existed) are not gated. Decided on the locked row,
    # in the same transaction as the status change, for every caller of this function.
    # The same rule stops an automatic release that skips the delivered step.
    if event in _DELIVERY_PIN_EVENTS:
        override_sql = (
            f"""    INSERT INTO public.audit_log(actor,action,entity_type,entity_id,after)
    VALUES ({actor_sql},'order.delivered_without_pin','order',o.id,
      jsonb_build_object('reason',{sql_literal(pin_override)},'event','{event.value}'));
    UPDATE public.order_delivery_pins SET verified_at = now(), verified_via = 'admin_override'
     WHERE order_id = o.id;
"""
            if pin_override
            else "    RAISE EXCEPTION 'ORDER_DELIVERY_PIN_REQUIRED';\n"
        )
        delivery_pin_gate_sql = (
            "  IF EXISTS (SELECT 1 FROM public.order_delivery_pins dp\n"
            "             WHERE dp.order_id = o.id AND dp.verified_at IS NULL) THEN\n"
            f"{override_sql}  END IF;\n"
        )
    else:
        delivery_pin_gate_sql = ""
    update_script = f"""
BEGIN;
SELECT set_config('app.order_actor', {sql_literal(actor_id)}, true);
SELECT set_config('app.order_note', {sql_literal(note)}, true);
SELECT set_config('app.order_return_restock', '{"on" if return_restock else "off"}', true);
SELECT public.lock_payment_checkout_scope(
  (SELECT checkout_group_id FROM public.orders WHERE id={order_sql}));
SELECT id, status FROM public.orders WHERE id={order_sql} FOR UPDATE;
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO $order_authority$
DECLARE o public.orders%rowtype; has_money boolean; has_uncertain_attempt boolean;
  has_inflight_attempt boolean;
BEGIN
  SELECT * INTO STRICT o FROM public.orders WHERE id={order_sql};
  IF NOT ({authority_sql}) THEN
    RAISE EXCEPTION 'ORDER_ACTOR_FORBIDDEN';
  END IF;
  IF o.status <> '{from_status}' THEN
    RAISE EXCEPTION 'ORDER_TRANSITION_CONFLICT';
  END IF;
{cod_phone_gate_sql}{delivery_pin_gate_sql}  has_money := public.order_has_collected_money(o.id);
  has_uncertain_attempt := EXISTS (
    SELECT 1 FROM public.order_payment_checkouts(o.id) scope
    JOIN public.payments p ON p.checkout_group_id=scope.checkout_group_id
    WHERE p.status NOT IN ('success','cancelled')
      AND (p.status<>'failed' OR coalesce(p.raw->>'terminal_provider_failure','false')<>'true')
  );
  -- A live attempt (initiated/ussd_pushed/pay_offline, or failed without a terminal
  -- provider verdict) may still succeed. Same predicate as the unpaid-cancel sweeper:
  -- expired/cancelled/terminally-failed attempts do not block.
  has_inflight_attempt := EXISTS (
    SELECT 1 FROM public.order_payment_checkouts(o.id) scope
    JOIN public.payments p ON p.checkout_group_id=scope.checkout_group_id
    WHERE p.status NOT IN ('success','expired','cancelled')
      AND (p.status<>'failed' OR coalesce(p.raw->>'terminal_provider_failure','false')<>'true')
      AND p.created_at > now() - interval '{IN_FLIGHT_ATTEMPT_MAX_AGE_MINUTES} minutes'
  );
  IF {str(cancel_blocked_by_inflight).lower()} AND has_inflight_attempt AND NOT has_money
     AND NOT o.cod THEN
    RAISE EXCEPTION 'ORDER_PAYMENT_IN_FLIGHT';
  END IF;
  -- A bundle's service booking that a set has consumed cannot be cancelled or rejected
  -- by the customer or vendor: the other members keep their share of the bundle
  -- discount only while it stands. An admin cancel (also how a resolved dispute
  -- cancels) is never blocked, so the customer's money is not stranded; it is
  -- audit-logged and the set's discount is then the vendor's cost.
  IF {str(cancellation).lower()} AND EXISTS (
    SELECT 1
    FROM public.order_items svc
    JOIN public.order_items used
      ON used.offer_snapshot ->> 'service_order_item_id' = svc.id::text
     AND used.item_kind <> 'service_deposit'
    JOIN public.orders used_ord ON used_ord.id = used.order_id
    LEFT JOIN public.checkout_groups used_cg ON used_cg.id = used_ord.checkout_group_id
    WHERE svc.order_id = o.id
      AND svc.item_kind = 'service_deposit'
      AND used_ord.status <> 'cancelled'
      AND coalesce(used_cg.status, '') NOT IN ('expired', 'abandoned')
  ) THEN
    IF {str(actor_role == ActorRole.ADMIN).lower()} THEN
      INSERT INTO public.audit_log(actor,action,entity_type,entity_id,after)
      VALUES ({actor_sql},'offers.service_booking_override','order',o.id,
        jsonb_build_object('event','{event.value}','reason',{sql_literal(note)},
          'set_discount_borne_by','vendor'));
    ELSE
      RAISE EXCEPTION 'ORDER_OFFER_SERVICE_IN_USE';
    END IF;
  END IF;
  IF {str(cancellation).lower()} AND has_money AND NOT o.cod THEN
    IF NOT {str(refund_authority).lower()} THEN
      RAISE EXCEPTION 'ORDER_REFUND_AUTHORITY_REQUIRED';
    END IF;
    -- An authorized cancellation reserves financial resolution, not a refund
    -- entitlement or provider payout. Existing release ownership is preserved.
    INSERT INTO public.order_money_gates(order_id,gate)
    SELECT o.id,'refund' WHERE NOT EXISTS (
      SELECT 1 FROM public.ledger_transactions
      WHERE order_id=o.id AND kind='release_to_vendor')
    ON CONFLICT(order_id) DO NOTHING;
  END IF;
  IF {str(cancellation).lower()} AND (has_money OR has_uncertain_attempt) AND NOT o.cod THEN
    INSERT INTO public.audit_log(actor,action,entity_type,entity_id,after)
    VALUES ({actor_sql},'order.financial_resolution_required','order',o.id,
      jsonb_build_object('event','{event.value}','reason',{sql_literal(note)},
        'collected_money',has_money,'uncertain_attempt',has_uncertain_attempt,
        'checkout_groups',(SELECT jsonb_agg(checkout_group_id)
                          FROM public.order_payment_checkouts(o.id))));
  END IF;
END $order_authority$;
UPDATE public.orders o
SET status = '{to_status}'
WHERE o.id = {order_sql} AND o.status = '{from_status}'
  AND (
    '{event.value}' NOT IN ({_PREPAID_GUARD_EVENTS_SQL})
    OR o.cod
    OR EXISTS (SELECT 1 FROM public.payments p
               JOIN public.checkout_groups c ON c.id=p.checkout_group_id
                 AND c.customer_id=o.customer_id
               WHERE p.checkout_group_id=o.checkout_group_id AND p.status='success')
  )
RETURNING o.status;
COMMIT;
"""
    update_result = run_sql_script(update_script)
    if not update_result.ok:
        error = update_result.error or ""
        if "ORDER_ACTOR_FORBIDDEN" in error:
            raise AppError(
                code="forbidden", message="Order actor is not authorized", http_status=403
            )
        if "ORDER_REFUND_AUTHORITY_REQUIRED" in error:
            raise RefundPathRequiredError()
        if "ORDER_COD_PHONE_UNCONFIRMED" in error:
            raise CodPhoneUnconfirmedError(
                from_status=from_status,
                event=event.value,
                actor_role=actor_role.value,
            )
        if "ORDER_DELIVERY_PIN_REQUIRED" in error:
            raise DeliveryPinRequiredError(
                from_status=from_status,
                event=event.value,
                actor_role=actor_role.value,
            )
        if "ORDER_OFFER_SERVICE_IN_USE" in error:
            raise AppError(
                code="offers.service_booking_in_use",
                message="This service booking is part of a bundle order and cannot be cancelled",
                http_status=409,
                details={"message_key": "offers.service_booking_in_use"},
            )
        if "ORDER_PAYMENT_IN_FLIGHT" in error:
            raise PaymentInFlightError(
                from_status=from_status,
                event=event.value,
                actor_role=actor_role.value,
            )
        if "ORDER_TRANSITION_CONFLICT" in error:
            current = _fetch_order_snapshot(order_id)
            if (
                cancellation
                and current is not None
                and is_order_paid(current)
                and not refund_authority
            ):
                raise RefundPathRequiredError()
            raise OrderTransitionError(
                "Concurrent transition changed order state",
                from_status=from_status,
                event=event.value,
                actor_role=actor_role.value,
            )
        raise RuntimeError(f"order transition failed: {update_result.error}")
    if not update_result.rows or update_result.rows[-1] != to_status:
        current = _fetch_order_snapshot(order_id)
        if (
            event in CANCELLATION_EVENTS
            and current is not None
            and is_order_paid(current)
            and not refund_authority
        ):
            raise RefundPathRequiredError()
        if (
            event in PREPAID_PAYMENT_REQUIRED_EVENTS
            and current is not None
            and not current.cod
            and not current.paid
        ):
            raise PrepaidPaymentRequiredError(
                from_status=current.status.value,
                event=event.value,
                actor_role=actor_role.value,
            )
        raise OrderTransitionError(
            "Concurrent transition changed order state",
            from_status=from_status,
            event=event.value,
            actor_role=actor_role.value,
        )

    # The guarded transition has committed: tell the customer. Best-effort and
    # idempotent (outbox dedupe on event + order); never blocks or rolls back.
    _notify_committed_transition(order_id, to_status)

    return TransitionOutcome(
        order_id=order_id,
        from_status=snapshot.status,
        to_status=to_status_enum,
        event=event,
        actor_id=actor_id,
        note=note,
    )


def _notify_committed_transition(order_id: str, to_status: str) -> None:
    if to_status == "completed":
        from app.services.invoicing.issue import try_issue_tax_invoice

        try_issue_tax_invoice(order_id)  # never raises; idempotent per order
    try:
        from app.services.notifications.lifecycle import notify_order_transition

        notify_order_transition(order_id, to_status)
    except Exception:
        logging.getLogger(__name__).warning(
            "order transition notification failed for %s", order_id, exc_info=True
        )


def fetch_latest_audit_event(order_id: str) -> dict[str, Any] | None:
    """Read the most recent order_events row for assertions."""
    order_sql = sql_uuid(order_id, "order_id")
    script = f"""
SELECT
  actor::text,
  from_status,
  to_status,
  coalesce(note, ''),
  id::text
FROM public.order_events
WHERE order_id = {order_sql}
ORDER BY created_at DESC, id DESC
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None
    parts = result.rows[0].split("|")
    if len(parts) != 5:
        return None
    return {
        "actor": parts[0] if parts[0] else None,
        "from_status": parts[1],
        "to_status": parts[2],
        "note": parts[3],
        "id": parts[4],
    }


def count_audit_events(order_id: str) -> int:
    order_sql = sql_uuid(order_id, "order_id")
    result = run_sql_script(
        f"SELECT count(*)::text FROM public.order_events WHERE order_id = {order_sql};"
    )
    if not result.ok or not result.rows:
        return 0
    return int(result.rows[0])
