"""COD ledger lifecycle — receivable, collection, reversal.

Cash model (platform-collect):
  Delivery agents remit collected cash to the platform. ``cod_collected`` credits
  ``platform_cash``; the vendor's net share is credited to ``vendor_payable`` for
  later payout. Commission is captured from the escrow pipeline opened at order time.

Who holds the cash is decided by who delivered the order, never by who clicks
(``cod_cash_holder``):
  * **Convergeo delivery** — the platform's rider collects items + fee and remits to
    the platform (platform-collect, above). Only ops (admin) may confirm it, and only
    once the rider's remittance is recorded; a vendor confirmation is refused.
  * **Pickup, or the shop delivered it itself** — the vendor takes the cash. Collection
    posts ``cod_collected_by_vendor`` (debit vendor_payable, credit cod_receivable),
    never ``platform_cash``: after commission capture + release the vendor's
    payable nets to what the vendor owes the platform (commission, and the delivery fee
    if the customer paid one), so a later payout cannot pay the vendor a second time.
    Vendor or admin may confirm.

Every first confirmation writes an ``audit_log`` row (``cod.collection_confirmed``)
naming the confirming actor and who holds the cash.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.errors import AppError
from app.services.commissions.engine import (
    capture_order_commission,
    compute_order_commission,
)
from app.services.db import SqlTransactionError, sql_transaction
from app.services.ledger.engine import (
    LedgerError,
    assert_postings_balanced,
    post_transaction,
    resolve_posting_account_ids,
)
from app.services.ledger.templates import (
    AccountRef,
    LedgerTemplate,
    PostingLeg,
    TemplateResult,
    commission_ngwee_from_bps,
)
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import (
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    OrderStatus,
    assert_order_actor_authorized,
    transition_order,
)
from app.services.payments.cod_booking_guard import (
    assert_door_payment_resolved,
    lock_order_money,
    release_guard_sql,
)
from app.services.payments.cod_cash_holder import (
    COLLECTED_BY_PLATFORM,
    COLLECTED_BY_VENDOR,
    assert_cash_received,
    load_cash_custody,
)

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

COD_RECEIVABLE_OPENED = "cod_receivable_opened"
COD_RECEIVABLE_REVERSED = "cod_receivable_reversed"

_COLLECTABLE_STATUSES = frozenset({OrderStatus.DELIVERED.value})
# A customer can confirm receipt (delivered → completed) before ops books the
# cash. Collection stays possible on such a completed order while no
# ``cod-collect-*`` transaction exists, so the cash can always be booked. No
# order transition is needed there (the order is already completed); the ledger
# post is idempotent and the confirmation is audited like any other.
_COMPLETED_UNCOLLECTED_STATUSES = frozenset({OrderStatus.COMPLETED.value})
_REFUSAL_STATUSES = frozenset({OrderStatus.SHIPPED.value})


class CodError(AppError):
    """COD lifecycle domain error."""


@dataclass(frozen=True, slots=True)
class CodOrderContext:
    order_id: str
    vendor_id: str
    status: str
    cod: bool
    fulfilment: str
    # What the customer pays in cash: items + delivery fee.
    collectable_ngwee: int
    commission_snapshot: dict[str, Any]
    # Vendor release is computed on items only; the delivery fee is platform
    # revenue (the platform pays the courier, D16).
    items_ngwee: int = 0
    delivery_fee_ngwee: int = 0
    # Never on a cash order; non-zero refuses the booking (see _assert_cod_order).
    coupon_discount_ngwee: int = 0
    platform_fee_ngwee: int = 0


@dataclass(frozen=True, slots=True)
class CodReceivableResult:
    order_id: str
    collectable_ngwee: int
    transaction_id: str
    created: bool


@dataclass(frozen=True, slots=True)
class CodCollectionResult:
    order_id: str
    collectable_ngwee: int
    commission_ngwee: int
    net_vendor_ngwee: int
    transaction_ids: tuple[str, ...]
    created: bool


@dataclass(frozen=True, slots=True)
class CodRefusalResult:
    order_id: str
    collectable_ngwee: int
    reversal_transaction_id: str
    from_status: str
    to_status: str
    created: bool


def _sql_uuid(value: str, field: str) -> str:
    if not _UUID_RE.match(value):
        msg = f"Invalid UUID for {field}"
        raise ValueError(msg)
    UUID(value)
    return f"'{value}'::uuid"


def _sql_nullable_uuid(value: str | None, field: str) -> str:
    if value is None:
        return "NULL"
    return _sql_uuid(value, field)


def _fetch_transaction_by_idempotency_key(idempotency_key: str) -> str | None:
    key_sql = sql_literal(idempotency_key)
    script = f"""
SELECT id::text
FROM public.ledger_transactions
WHERE idempotency_key = {key_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok:
        raise LedgerError(f"idempotency lookup failed: {result.error}")
    if not result.rows:
        return None
    return result.rows[0]


def _cod_receivable_opened_template(*, receivable_ngwee: int, vendor_id: str) -> TemplateResult:
    """Order-time COD receivable paired with escrow (prepaid pipeline without Lenco).

    Debit cod_receivable (vendor) (+receivable).
    Credit escrow (−receivable).
    """
    if receivable_ngwee <= 0:
        raise ValueError("receivable_ngwee must be positive")
    legs = (
        PostingLeg(AccountRef("cod_receivable", vendor_id), receivable_ngwee),
        PostingLeg(AccountRef("escrow"), -receivable_ngwee),
    )
    assert_postings_balanced(legs)
    return TemplateResult(kind=COD_RECEIVABLE_OPENED, legs=legs)


def _cod_receivable_reversed_template(*, receivable_ngwee: int, vendor_id: str) -> TemplateResult:
    """Reverse an open COD receivable on refused/uncollected delivery.

    Debit escrow (+receivable).
    Credit cod_receivable (vendor) (−receivable).
    """
    if receivable_ngwee <= 0:
        raise ValueError("receivable_ngwee must be positive")
    legs = (
        PostingLeg(AccountRef("escrow"), receivable_ngwee),
        PostingLeg(AccountRef("cod_receivable", vendor_id), -receivable_ngwee),
    )
    assert_postings_balanced(legs)
    return TemplateResult(kind=COD_RECEIVABLE_REVERSED, legs=legs)


def _post_template_result(
    *,
    idempotency_key: str,
    template_result: TemplateResult,
    order_id: str | None = None,
) -> tuple[str, bool]:
    """Post balanced legs with idempotency (local templates not in M08-P05 registry)."""
    key = idempotency_key.strip()
    if not key:
        raise ValueError("idempotency_key must not be empty")

    existing = _fetch_transaction_by_idempotency_key(key)
    if existing is not None:
        return existing, False

    assert_postings_balanced(template_result.legs)
    resolved_postings = resolve_posting_account_ids(template_result.legs)

    txn_id = str(uuid.uuid4())
    txn_sql = _sql_uuid(txn_id, "transaction_id")
    key_sql = sql_literal(key)
    kind_sql = sql_literal(template_result.kind)

    posting_rows = ",\n".join(
        f"({_sql_uuid(account_id, 'account_id')}, {amount})"
        for account_id, amount in resolved_postings
    )

    script = f"""
BEGIN;
WITH ins AS (
  INSERT INTO public.ledger_transactions (
    id,
    kind,
    idempotency_key,
    checkout_group_id,
    order_id,
    payment_id,
    payout_id,
    refund_id
  )
  VALUES (
    {txn_sql},
    {kind_sql},
    {key_sql},
    NULL,
    {_sql_nullable_uuid(order_id, "order_id")},
    NULL,
    NULL,
    NULL
  )
  ON CONFLICT (idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING
  RETURNING id
),
posted AS (
  INSERT INTO public.ledger_postings (transaction_id, account_id, amount_ngwee)
  SELECT ins.id, vals.account_id, vals.amount_ngwee
  FROM ins
  CROSS JOIN (
    VALUES
      {posting_rows}
  ) AS vals(account_id, amount_ngwee)
  RETURNING transaction_id
)
SELECT id::text FROM ins;
COMMIT;
"""
    insert_result = run_sql_script(script)
    if not insert_result.ok:
        raise LedgerError(f"ledger post failed: {insert_result.error}")

    if insert_result.rows:
        return insert_result.rows[-1], True

    existing = _fetch_transaction_by_idempotency_key(key)
    if existing is None:
        raise LedgerError("idempotent insert race lost but transaction not found")
    return existing, False


def _load_cod_order(order_id: str) -> CodOrderContext:
    order_sql = _sql_uuid(order_id, "order_id")
    script = f"""
SELECT
  o.id::text,
  o.vendor_id::text,
  o.status,
  o.cod::text,
  o.fulfilment,
  o.delivery_fee_ngwee::text,
  o.commission_snapshot::text,
  coalesce((
    SELECT sum(oi.qty * oi.unit_price_ngwee)::text
    FROM public.order_items oi
    WHERE oi.order_id = o.id
  ), '0'),
  coalesce(to_jsonb(o) ->> 'coupon_discount_ngwee', '0'),
  coalesce(to_jsonb(o) ->> 'platform_fee_ngwee', '0')
FROM public.orders o
WHERE o.id = {order_sql};
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise CodError(
            code="not_found",
            message="Order not found",
            http_status=404,
        )
    parts = result.rows[0].split("|")
    if len(parts) != 10:
        raise CodError(
            code="internal_error",
            message="Unexpected order row shape",
            http_status=500,
        )
    snapshot_raw = parts[6]
    snapshot: dict[str, Any] = json.loads(snapshot_raw) if snapshot_raw else {}
    subtotal = int(parts[7])
    delivery_fee = int(parts[5])
    return CodOrderContext(
        order_id=parts[0],
        vendor_id=parts[1],
        status=parts[2],
        cod=parts[3].lower() in {"t", "true"},
        fulfilment=parts[4],
        collectable_ngwee=subtotal + delivery_fee,
        commission_snapshot=snapshot,
        items_ngwee=subtotal,
        delivery_fee_ngwee=delivery_fee,
        coupon_discount_ngwee=int(parts[8]),
        platform_fee_ngwee=int(parts[9]),
    )


def _assert_cod_order(ctx: CodOrderContext) -> None:
    if not ctx.cod:
        raise CodError(
            code="cod_not_applicable",
            message="Order is not cash-on-delivery",
            http_status=409,
        )
    # Cash is booked as items + delivery. Checkout never sells a cash order with a coupon
    # or a platform fee (the coupon is also a database constraint), so an order that has
    # one would be booked for another amount than the buyer paid: refuse it.
    if ctx.coupon_discount_ngwee != 0 or ctx.platform_fee_ngwee != 0:
        raise CodError(
            code="cod_total_mismatch",
            message="This cash order's total has a coupon or platform fee, so it was not booked",
            http_status=409,
            details={
                "coupon_discount_ngwee": ctx.coupon_discount_ngwee,
                "platform_fee_ngwee": ctx.platform_fee_ngwee,
            },
        )
    if ctx.collectable_ngwee <= 0:
        raise CodError(
            code="validation_error",
            message="COD collectable amount must be positive",
            http_status=422,
        )


def receivable_idempotency_key(order_id: str) -> str:
    return f"cod-receivable-{order_id}"


def collection_idempotency_key(order_id: str) -> str:
    return f"cod-collect-{order_id}"


def reversal_idempotency_key(order_id: str) -> str:
    return f"cod-reversal-{order_id}"


def record_cod_receivable(*, order_id: str) -> CodReceivableResult:
    """Post order-time COD receivable (paired with escrow for commission pipeline)."""
    ctx = _load_cod_order(order_id)
    _assert_cod_order(ctx)

    template = _cod_receivable_opened_template(
        receivable_ngwee=ctx.collectable_ngwee,
        vendor_id=ctx.vendor_id,
    )
    txn_id, created = _post_template_result(
        idempotency_key=receivable_idempotency_key(order_id),
        template_result=template,
        order_id=order_id,
    )
    return CodReceivableResult(
        order_id=order_id,
        collectable_ngwee=ctx.collectable_ngwee,
        transaction_id=txn_id,
        created=created,
    )


#: The rail that actually took the money, read from the collection posting itself.
_COLLECTOR_BY_LEDGER_KIND = {
    LedgerTemplate.COD_COLLECTED.value: COLLECTED_BY_PLATFORM,
    LedgerTemplate.COD_COLLECTED_BY_VENDOR.value: COLLECTED_BY_VENDOR,
    LedgerTemplate.DOOR_PAYMENT_COLLECTED.value: "mobile_money",
}


def _record_collection_audit(
    *,
    ctx: CodOrderContext,
    actor_id: str,
    actor_role: ActorRole,
    collected_by: str,
    transaction_id: str,
    net_vendor_ngwee: int,
    repaired: bool = False,
) -> None:
    """Write the collection audit once per order, also when a retry finds it missing."""
    from app.services.payments.cod_booking_guard import ensure_collection_audit

    after: dict[str, Any] = {
        "collected_by": collected_by,
        "actor_role": actor_role.value,
        "collectable_ngwee": ctx.collectable_ngwee,
        "delivery_fee_ngwee": ctx.delivery_fee_ngwee,
        "net_vendor_ngwee": net_vendor_ngwee,
        "transaction_id": transaction_id,
    }
    if repaired:
        after["repaired"] = True
    ensure_collection_audit(
        order_id=ctx.order_id,
        actor_id=actor_id if _UUID_RE.match(actor_id) else None,
        before={"status": ctx.status},
        after=after,
    )


def cod_booking_status(order_id: str) -> Any:
    """What a confirmed cash collection still lacks (admin read model), or ``None``.

    Best effort by design: it only drives the "finish booking" hint, never a money step,
    so any failure answers ``None`` (hint hidden) rather than guessing.
    """
    from app.services.escrow.release_accounting import (
        compute_release_amounts,
        release_blocked_reason,
    )
    from app.services.payments.cod_booking_guard import booking_state

    try:
        ctx = _load_cod_order(order_id)
        if not ctx.cod:
            return None
        # A refunded/cancelled order can never be finished: no hint, no dead Finish button.
        if release_blocked_reason(status=ctx.status, order_id=order_id) is not None:
            return None
        amounts = compute_release_amounts(
            order_id=order_id,
            gross_ngwee=ctx.items_ngwee,
            commission_snapshot=ctx.commission_snapshot,
        )
        return booking_state(
            order_id,
            expects_commission=amounts.commission_ngwee > 0,
            expects_delivery_fee=ctx.delivery_fee_ngwee > 0,
            expects_release=amounts.net_ngwee > 0,
            order_status=str(ctx.status),
        )
    except Exception:  # noqa: BLE001 - a read-model hint must never break the order page
        return None


def cash_booking_preview(order_id: str) -> tuple[str, str | None] | None:
    """(who took the cash, why it cannot be booked yet) for a cash order not yet booked.

    Read model for the admin order page. ``None`` when unknown: the page then shows no
    hint, and the server still decides when the button is pressed.
    """
    from app.services.payments import door as door_payments

    try:
        ctx = _load_cod_order(order_id)
        if door_payments.paid_by_mobile_money(order_id):
            return "mobile_money", None
        custody = load_cash_custody(order_id)
        return custody.collected_by, custody.blocked_reason(ctx.collectable_ngwee)
    except Exception:  # noqa: BLE001 - a read-model hint must never break the order page
        return None


def confirm_cod_collection(
    *,
    order_id: str,
    actor_id: str,
    note: str,
    actor_role: ActorRole = ActorRole.ADMIN,
) -> CodCollectionResult:
    """Book a delivered order's cash: collection, commission, delivery fee, vendor net.

    One transaction under the order money lock: every check and every posting commits
    together or not at all, so a refusal or a crash part-way leaves nothing half-booked
    and no claimed gate behind. An order half-booked by an earlier release is still
    finished by the same call (each posting is idempotent).
    """
    if actor_role not in (ActorRole.VENDOR, ActorRole.ADMIN):
        raise CodError(
            code="forbidden",
            message="Only operations or the collecting vendor may confirm COD cash",
            http_status=403,
        )
    try:
        with sql_transaction():
            lock_order_money(order_id)
            result = _book_collection_locked(
                order_id=order_id, actor_id=actor_id, actor_role=actor_role
            )
    except SqlTransactionError as exc:
        raise CodError(
            code="cod_booking_failed",
            message="The cash booking did not finish. Try again: nothing is booked twice",
            http_status=503,
            details={"reason": str(exc)},
        ) from exc

    # Flip delivered→completed when collect books (or heal after a prior crash).
    # Separate on purpose: it takes its own locks and is retried by the same call.
    # Idempotent retries may already be completed — ignore illegal transitions.
    from app.services.orders.state import OrderTransitionError

    try:
        transition_order(
            order_id=order_id,
            event=OrderEvent.AUTO_CONFIRM,
            actor_role=ActorRole.SYSTEM,
            actor_id=SYSTEM_ACTOR_ID,
            note=note,
        )
    except OrderTransitionError:
        pass
    return result


def _assert_collection_allowed(ctx: CodOrderContext) -> None:
    """Order status, refund and dispute checks (the caller holds the order money lock)."""
    from app.services.escrow.release_accounting import (
        ReleaseAccountingError,
        order_has_open_dispute,
        release_blocked_reason,
    )

    allowed = _COLLECTABLE_STATUSES | _COMPLETED_UNCOLLECTED_STATUSES
    # Also when the collect row already exists (a door-paid order still on its way): the
    # commission and the shop release below must never post before delivery.
    if ctx.status not in allowed:
        raise CodError(
            code="cod_invalid_status",
            message="COD collection requires a delivered order",
            http_status=409,
            details={"status": ctx.status, "required": sorted(allowed)},
        )

    blocked = release_blocked_reason(status=ctx.status, order_id=ctx.order_id)
    if blocked is not None:
        raise CodError(
            code="release_blocked",
            message="COD collection/release is blocked for this order",
            http_status=409,
            details={"reason": blocked},
        )

    # Confirming cash also releases the shop's net. An open dispute holds that release
    # (the release workflows check it), so refuse here rather than pay out around it.
    # Opening a dispute takes the lock we hold, so none can slip in before we commit.
    try:
        dispute_open = order_has_open_dispute(ctx.order_id)
    except ReleaseAccountingError as exc:
        raise CodError(
            code="dispute_lookup_failed",
            message="Could not check for an open dispute, so cash was not booked",
            http_status=503,
            details={"reason": str(exc) if str(exc) else "dispute_lookup_failed"},
        ) from exc
    if dispute_open:
        raise CodError(
            code="release_held",
            message="This order has an open dispute. Resolve it before confirming the cash",
            http_status=409,
            details={"reason": "open_dispute"},
        )


def _book_collection_locked(
    *, order_id: str, actor_id: str, actor_role: ActorRole
) -> CodCollectionResult:
    """Every check and posting of ``confirm_cod_collection``, inside its transaction."""
    from app.services.escrow.order_money_gate import (
        OrderMoneyGateError,
        claim_release_gate,
    )
    from app.services.escrow.release_accounting import (
        ReleaseAccountingError,
        capture_order_delivery_fee,
        compute_release_amounts,
        post_order_delivery_funding,
    )
    from app.services.payments import door as door_payments

    ctx = _load_cod_order(order_id)
    _assert_cod_order(ctx)

    custody = load_cash_custody(order_id)
    if actor_role == ActorRole.VENDOR and custody.collected_by != COLLECTED_BY_VENDOR:
        # The rider collects this cash for the platform: only ops may book it, once
        # the remittance arrives (otherwise platform_cash is invented).
        raise CodError(
            code="cod_platform_collects",
            message="Cash for delivered COD orders is confirmed by Convergeo operations",
            http_status=403,
            details={"fulfilment": ctx.fulfilment, "collected_by": custody.collected_by},
        )
    _assert_collection_allowed(ctx)

    collect_key = collection_idempotency_key(order_id)
    already_collected = _fetch_transaction_by_idempotency_key(collect_key) is not None
    paid_by_door_mobile_money = door_payments.paid_by_mobile_money(order_id)
    if not already_collected:
        # Not yet booked: an unsettled or unknown door payment, or a failed lookup, refuses
        # (a booking that already exists is only being finished, so it is not re-judged).
        assert_door_payment_resolved(order_id)
        if not paid_by_door_mobile_money:
            assert_cash_received(custody, collectable_ngwee=ctx.collectable_ngwee)

    try:
        amounts = compute_release_amounts(
            order_id=order_id,
            gross_ngwee=ctx.items_ngwee,
            commission_snapshot=ctx.commission_snapshot,
        )
    except ReleaseAccountingError as exc:
        raise CodError(
            code="invalid_commission_snapshot",
            message="COD release requires a usable commission snapshot",
            http_status=409,
            details={"reason": str(exc) if str(exc) else "invalid_commission_snapshot"},
        ) from exc

    try:
        claim_release_gate(order_id)
    except OrderMoneyGateError as exc:
        raise CodError(
            code="release_blocked",
            message="COD release is blocked for this order",
            http_status=409 if exc.code == "order_refunded" else 503,
            details={"reason": exc.code},
        ) from exc

    # A door payment books its collection when the money arrives, before delivery. The
    # booking is only a repair when one of this function's own postings already exists.
    repaired = _booking_already_started(order_id) or (
        already_collected and not paid_by_door_mobile_money
    )
    if _fetch_transaction_by_idempotency_key(receivable_idempotency_key(order_id)) is None:
        record_cod_receivable(order_id=order_id)

    txn_ids: list[str] = []

    # Pay at the door: an order paid by verified mobile money must never be
    # booked as cash the rider collected (and owes). Book its door collection
    # first under the shared cod-collect key; the post below then resolves to it.
    if paid_by_door_mobile_money:
        door_payments.book_door_collection_for_order(order_id)

    collected = post_transaction(
        idempotency_key=collect_key,
        template=(
            LedgerTemplate.COD_COLLECTED_BY_VENDOR
            if custody.collected_by == COLLECTED_BY_VENDOR
            else LedgerTemplate.COD_COLLECTED
        ),
        order_id=order_id,
        collected_ngwee=ctx.collectable_ngwee,
        vendor_id=ctx.vendor_id,
    )
    txn_ids.append(collected.id)
    # Always: a retry of a booking that lost its audit writes the audit it is missing,
    # exactly once (the write is guarded under the order lock).
    _record_collection_audit(
        ctx=ctx,
        actor_id=actor_id,
        actor_role=actor_role,
        collected_by=_COLLECTOR_BY_LEDGER_KIND.get(collected.kind, custody.collected_by),
        transaction_id=collected.id,
        net_vendor_ngwee=amounts.net_ngwee,
        repaired=repaired,
    )

    captured = capture_order_commission(
        order_id=order_id,
        commission_snapshot=ctx.commission_snapshot,
        idempotency_key_prefix=f"cod-commission-{order_id}",
    )
    txn_ids.extend(captured.posted_transaction_ids)

    delivery_txn = capture_order_delivery_fee(
        order_id=order_id,
        delivery_fee_ngwee=ctx.delivery_fee_ngwee,
    )
    if delivery_txn is not None:
        txn_ids.append(delivery_txn)

    funding_txn = post_order_delivery_funding(order_id=order_id)
    if funding_txn is not None:
        txn_ids.append(funding_txn)

    if amounts.net_ngwee > 0:
        txn_ids.append(_release_vendor_net(ctx, net_ngwee=amounts.net_ngwee))

    return CodCollectionResult(
        order_id=order_id,
        collectable_ngwee=ctx.collectable_ngwee,
        commission_ngwee=amounts.commission_ngwee,
        net_vendor_ngwee=amounts.net_ngwee,
        transaction_ids=tuple(txn_ids),
        created=collected.created,
    )


def _booking_already_started(order_id: str) -> bool:
    """True when an earlier, unfinished confirmation left some of its postings behind."""
    result = run_sql_script(
        "SELECT count(*)::text FROM public.ledger_transactions "
        f"WHERE order_id = {_sql_uuid(order_id, 'order_id')} AND kind IN "
        "('commission_capture', 'delivery_fee_capture', 'release_to_vendor');"
    )
    if not result.ok or not result.rows:
        raise LedgerError(f"booking lookup failed: {result.error}")
    return result.rows[0] != "0"


def _release_vendor_net(ctx: CodOrderContext, *, net_ngwee: int) -> str:
    """Release the shop's net, refusing a second release or more than escrow holds."""
    try:
        return post_transaction(
            idempotency_key=f"cod-release-{ctx.order_id}",
            template=LedgerTemplate.RELEASE_TO_VENDOR,
            order_id=ctx.order_id,
            net_ngwee=net_ngwee,
            vendor_id=ctx.vendor_id,
            precondition_sql=release_guard_sql(ctx.order_id, net_ngwee),
        ).id
    except LedgerError as exc:
        if "release_already_posted" in str(exc) or "escrow_release_exceeds_held" in str(exc):
            raise CodError(
                code="release_not_payable",
                message=(
                    "The shop's payment for this order was already made or the held "
                    "cash no longer covers it. Check the order's ledger before finishing"
                ),
                http_status=409,
                details={"reason": "already_released_or_exceeds_held"},
            ) from exc
        if "release_held_open_dispute" in str(exc):
            raise CodError(
                code="release_held",
                message="This order has an open dispute. Resolve it before finishing the cash",
                http_status=409,
                details={"reason": "open_dispute"},
            ) from exc
        raise


def refuse_cod_collection(
    *,
    order_id: str,
    actor_role: ActorRole,
    actor_id: str,
    note: str,
) -> CodRefusalResult:
    """Refused/uncollected delivery — cancel order and reverse COD receivable."""
    ctx = _load_cod_order(order_id)
    _assert_cod_order(ctx)

    reversal_key = reversal_idempotency_key(order_id)
    existing = _fetch_transaction_by_idempotency_key(reversal_key)
    if existing is not None:
        if ctx.status == OrderStatus.CANCELLED.value:
            return CodRefusalResult(
                order_id=order_id,
                collectable_ngwee=ctx.collectable_ngwee,
                reversal_transaction_id=existing,
                from_status=ctx.status,
                to_status=OrderStatus.CANCELLED.value,
                created=False,
            )
        # The reversal was posted but the cancel did not land (the transition failed
        # or the process died between the two steps). Finish the cancel now instead
        # of reporting CANCELLED while the order is still open. The reversal is not
        # re-posted: its idempotency key already exists.
        outcome = transition_order(
            order_id=order_id,
            event=OrderEvent.CANCEL,
            actor_role=actor_role,
            actor_id=actor_id,
            note=note,
        )
        return CodRefusalResult(
            order_id=order_id,
            collectable_ngwee=ctx.collectable_ngwee,
            reversal_transaction_id=existing,
            from_status=outcome.from_status.value,
            to_status=outcome.to_status.value,
            created=False,
        )

    if _fetch_transaction_by_idempotency_key(collection_idempotency_key(order_id)) is not None:
        # Paid at the door (mobile money) before handover: the money is in, so a
        # refusal now is a refund (payout), never a silent receivable reversal.
        raise CodError(
            code="cod_already_collected",
            message="This order is already paid; handle the refusal as a refund",
            http_status=409,
        )

    if ctx.status not in _REFUSAL_STATUSES:
        raise CodError(
            code="cod_invalid_status",
            message="COD refusal is only allowed for shipped orders",
            http_status=409,
            details={"status": ctx.status, "allowed": sorted(_REFUSAL_STATUSES)},
        )

    # Refuse an unauthorised actor before anything is posted to the ledger.
    assert_order_actor_authorized(order_id=order_id, actor_role=actor_role, actor_id=actor_id)

    receivable_key = receivable_idempotency_key(order_id)
    if _fetch_transaction_by_idempotency_key(receivable_key) is None:
        record_cod_receivable(order_id=order_id)

    template = _cod_receivable_reversed_template(
        receivable_ngwee=ctx.collectable_ngwee,
        vendor_id=ctx.vendor_id,
    )
    txn_id, created = _post_template_result(
        idempotency_key=reversal_key,
        template_result=template,
        order_id=order_id,
    )

    outcome = transition_order(
        order_id=order_id,
        event=OrderEvent.CANCEL,
        actor_role=actor_role,
        actor_id=actor_id,
        note=note,
    )

    return CodRefusalResult(
        order_id=order_id,
        collectable_ngwee=ctx.collectable_ngwee,
        reversal_transaction_id=txn_id,
        from_status=outcome.from_status.value,
        to_status=outcome.to_status.value,
        created=created,
    )


def commission_from_snapshot(snapshot: Mapping[str, Any]) -> int:
    """Expose integer-exact commission for tests and callers."""
    return compute_order_commission(snapshot).commission_ngwee


def commission_ngwee_for_collectable(
    *,
    collectable_ngwee: int,
    commission_snapshot: Mapping[str, Any],
    delivery_fee_ngwee: int = 0,
) -> tuple[int, int]:
    """Return (commission_ngwee, net_vendor_ngwee) from a purchase-time snapshot.

    The delivery fee inside ``collectable_ngwee`` is platform revenue, never vendor net.
    """
    commission = compute_order_commission(commission_snapshot).commission_ngwee
    return commission, collectable_ngwee - delivery_fee_ngwee - commission


def expected_collection_posting_legs(
    *,
    collectable_ngwee: int,
    commission_bps: int,
    vendor_id: str,
    delivery_fee_ngwee: int = 0,
) -> tuple[tuple[str, str | None, int], ...]:
    """Return signed legs for collection confirm (cash + commission + fee + vendor net).

    ``collectable_ngwee`` is items + delivery fee; commission and the vendor's
    net are computed on items only, the fee goes to ``delivery_revenue``.
    """
    items = collectable_ngwee - delivery_fee_ngwee
    commission = commission_ngwee_from_bps(
        gross_ngwee=items,
        commission_bps=commission_bps,
    )
    net = items - commission
    legs: list[tuple[str, str | None, int]] = [
        ("platform_cash", None, collectable_ngwee),
        ("cod_receivable", vendor_id, -collectable_ngwee),
        ("escrow", None, commission),
        ("commission_revenue", None, -commission),
    ]
    if delivery_fee_ngwee > 0:
        legs.extend(
            [
                ("escrow", None, delivery_fee_ngwee),
                ("delivery_revenue", None, -delivery_fee_ngwee),
            ]
        )
    legs.extend([("escrow", None, net), ("vendor_payable", vendor_id, -net)])
    return tuple(legs)
