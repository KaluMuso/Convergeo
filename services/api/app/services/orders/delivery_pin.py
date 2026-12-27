"""Buyer delivery PIN (#1811 part 1).

A new delivery order carries a 4-digit PIN that only the buyer can read. The order becomes
``delivered`` (which starts the 48h auto-confirm clock) only after the PIN is verified, or an
admin overrides it with a written reason. The gate itself lives in ``transition_order`` so no
caller can bypass it; this module reads the PIN for the buyer and verifies a typed PIN.

Orders placed while the ``delivery_pin`` flag was off have no row and are not gated.
"""

from __future__ import annotations

import logging
from typing import Literal

from app.errors import AppError
from app.services.orders.audit import run_sql_script
from app.services.orders.state import (
    ActorRole,
    OrderEvent,
    TransitionOutcome,
    assert_order_actor_authorized,
    check_order_transition,
    sql_uuid,
    transition_order,
)

logger = logging.getLogger(__name__)

#: What the shop's order page shows: nothing, the PIN entry, or "Convergeo will confirm it".
ShopPinState = Literal["none", "open", "review"]


class DeliveryPinLockedError(AppError):
    def __init__(self, *, retry_after: int) -> None:
        super().__init__(
            code="delivery_pin_locked",
            message="Too many wrong PINs; try again later",
            http_status=429,
            details={"retry_after": max(retry_after, 1)},
        )


class DeliveryPinInvalidError(AppError):
    def __init__(self, *, attempts_remaining: int) -> None:
        super().__init__(
            code="delivery_pin_invalid",
            message="That PIN does not match",
            http_status=422,
            details={"attempts_remaining": attempts_remaining},
        )


class DeliveryPinMissingError(AppError):
    """The PIN route proves the handover, so it cannot serve an order that has no PIN."""

    def __init__(self) -> None:
        super().__init__(
            code="delivery_pin_not_set",
            message="This order has no delivery PIN",
            http_status=409,
        )


class DeliveryPinReviewError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="delivery_pin_admin_review",
            message="Too many wrong PINs on this order; an admin must confirm the delivery",
            http_status=409,
        )


def get_buyer_pin(order_id: str, customer_id: str) -> str | None:
    """The PIN for the order's own customer.

    ``None`` for anyone else, for an order without a PIN, and once the lifetime wrong-try
    limit is hit: that PIN no longer works, so the buyer must not be told to use it.
    """
    result = run_sql_script(
        "SELECT p.pin FROM public.order_delivery_pins p "
        "JOIN public.orders o ON o.id = p.order_id "
        f"WHERE p.order_id = {sql_uuid(order_id, 'order_id')} "
        f"AND o.customer_id = {sql_uuid(customer_id, 'customer_id')} "
        "AND p.admin_review_at IS NULL;"
    )
    return result.rows[0] if result.ok and result.rows else None


def shop_pin_state(order_id: str) -> ShopPinState:
    """Whether the shop still has to enter the buyer's PIN. Never reads the PIN itself.

    A verified PIN on an order that is still ``shipped`` (the delivery step failed after the PIN
    matched) stays ``open`` so the shop can finish it. A failed lookup is logged and shown as
    ``none``: the order page must still open, and the PIN gate itself is in the transition.
    """
    result = run_sql_script(
        "SELECT CASE WHEN admin_review_at IS NOT NULL AND verified_at IS NULL "
        "THEN 'review' ELSE 'open' END FROM public.order_delivery_pins "
        f"WHERE order_id = {sql_uuid(order_id, 'order_id')};"
    )
    if not result.ok:
        logger.warning("delivery_pin_state_lookup_failed", extra={"order_id": order_id})
        return "none"
    if not result.rows:
        return "none"
    return "review" if result.rows[-1] == "review" else "open"


def awaits_admin(order_id: str) -> bool:
    """True once too many wrong tries mean only an admin can settle this delivery."""
    result = run_sql_script(
        "SELECT 1 FROM public.order_delivery_pins "
        f"WHERE order_id = {sql_uuid(order_id, 'order_id')} "
        "AND admin_review_at IS NOT NULL AND verified_at IS NULL;"
    )
    return bool(result.ok and result.rows)


def verify_delivery_pin(order_id: str, pin: str, *, via: str = "pin") -> str:
    """Verify under a row lock. Returns ``none``/``already``/``ok`` or raises on a bad try."""
    # The typed PIN is a bound parameter, never SQL text, so a failed or timed-out statement
    # cannot write it to the Postgres server log. The error text is not repeated either.
    result = run_sql_script(
        "SELECT public.verify_order_delivery_pin("
        f"{sql_uuid(order_id, 'order_id')}, %s::text, %s::text);",
        (pin, via),
    )
    if not result.ok or not result.rows:
        raise RuntimeError("delivery pin verification failed")
    outcome = result.rows[-1]
    if outcome == "review":
        raise DeliveryPinReviewError()
    if outcome.startswith("locked:"):
        raise DeliveryPinLockedError(retry_after=int(outcome.split(":", 1)[1]))
    if outcome.startswith("invalid:"):
        raise DeliveryPinInvalidError(attempts_remaining=int(outcome.split(":", 1)[1]))
    return outcome


def deliver_with_pin(
    *, order_id: str, pin: str, actor_role: ActorRole, actor_id: str, note: str
) -> TransitionOutcome:
    """Verify the buyer's PIN, then move the order to delivered through the guarded transition.

    Every rule the transition enforces is checked first, so a wrong actor or a wrong order
    state never burns a PIN try. Admin overrides go through ``transition_order`` directly.
    """
    if actor_role == ActorRole.ADMIN:
        raise ValueError("admins override with a written reason, they do not use the PIN")
    assert_order_actor_authorized(order_id=order_id, actor_role=actor_role, actor_id=actor_id)
    # The PIN itself is verified next, so the read-only PIN mirror is skipped here.
    check_order_transition(
        order_id=order_id,
        event=OrderEvent.MARK_DELIVERED,
        actor_role=actor_role,
        check_delivery_pin=False,
    )
    if verify_delivery_pin(order_id, pin) == "none":
        raise DeliveryPinMissingError()
    return transition_order(
        order_id=order_id,
        event=OrderEvent.MARK_DELIVERED,
        actor_role=actor_role,
        actor_id=actor_id,
        note=note,
    )
