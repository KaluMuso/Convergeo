"""Escrow release rules — buyer-confirm, auto timers, dispute hold, idempotent ledger post."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from app.services.commissions.engine import capture_order_commission, compute_order_commission
from app.services.escrow.order_money_gate import (
    OrderMoneyGateError,
    claim_release_gate,
)
from app.services.escrow.release_accounting import (
    OPEN_DISPUTE_STATUSES as OPEN_DISPUTE_STATUSES,
)
from app.services.escrow.release_accounting import (
    ReleaseAccountingError,
    capture_order_delivery_fee,
    compute_release_amounts,
    delivery_fee_already_captured,
    delivery_fee_refunded_ngwee,
    order_has_open_dispute,
    order_has_refund_remainder,
    post_order_delivery_funding,
    release_blocked_reason,
    release_remainder_snapshot,
    scale_commission_snapshot_for_gross,
)
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import SYSTEM_ACTOR_ID
from app.services.points.ledger import try_award_after_release

DEFAULT_RELEASE_AFTER_DELIVERED_HOURS = 48
DEFAULT_RELEASE_AFTER_SHIPPED_DAYS = 7

RELEASE_ELIGIBLE_STATUSES = frozenset({"shipped", "delivered", "completed"})
# A shipped order whose latest courier dispatch ended without delivery never
# reaches the vendor on a timer: the parcel is lost, refused or back at the shop.
UNDELIVERED_DISPATCH_STATUSES = frozenset({"failed", "cancelled"})


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


ReleaseOutcome = Literal["held", "released", "already_released", "not_eligible"]


@dataclass(frozen=True, slots=True)
class ReleaseResult:
    order_id: str
    outcome: ReleaseOutcome
    reason: str
    rule: str | None = None
    transaction_id: str | None = None
    net_ngwee: int | None = None


@dataclass(frozen=True, slots=True)
class ReleaseSweepResult:
    scanned: int
    released: int
    held: int
    already_released: int
    not_eligible: int


@dataclass(frozen=True, slots=True)
class _OrderContext:
    order_id: str
    status: str
    vendor_id: str
    checkout_group_id: str
    cod: bool
    commission_snapshot: dict[str, Any]
    # Vendor release gross = item subtotal only; the delivery fee is platform
    # revenue (the platform pays the courier, D16) and is captured separately.
    gross_ngwee: int
    has_open_dispute: bool | None
    already_released: bool
    buyer_confirmed: bool
    delivered_at: datetime | None
    shipped_at: datetime | None
    has_escrow_evidence: bool
    delivery_fee_ngwee: int = 0
    # A delivery order whose buyer PIN was never verified: never paid by the shipped timer.
    delivery_pin_unverified: bool = False


def release_idempotency_key(order_id: str) -> str:
    return f"release-{order_id}"


def _sql_uuid(value: str, field: str) -> str:
    return f"'{value}'::uuid"


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value or not value.strip():
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _read_config_int(key: str, default: int) -> int:
    key_sql = sql_literal(key)
    script = f"""
SELECT value::text
FROM public.platform_config
WHERE key = {key_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return default
    raw = result.rows[0].strip()
    if raw.isdigit():
        return int(raw)
    if raw.startswith('"') and raw.endswith('"') and raw[1:-1].isdigit():
        return int(raw[1:-1])
    return default


def _already_released(order_id: str) -> bool:
    key_sql = sql_literal(release_idempotency_key(order_id))
    script = f"""
SELECT id::text
FROM public.ledger_transactions
WHERE idempotency_key = {key_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    return bool(result.ok and result.rows)


def _has_escrow_ledger_evidence(order_id: str, checkout_group_id: str) -> bool:
    """True when collection posted escrow hold / charge for this order or checkout.

    Product release must not invent funded escrow — mirror event_release's paid gate
    with ledger evidence (PAY-01). Prefer ledger kinds; fall back to payments.success.
    """
    order_sql = _sql_uuid(order_id, "order_id")
    group_sql = _sql_uuid(checkout_group_id, "checkout_group_id")
    hold_key = sql_literal(f"escrow-hold-{order_id}")
    charge_key = sql_literal(f"prepaid-charge-checkout-{checkout_group_id}")
    script = f"""
SELECT 1
FROM public.ledger_transactions
WHERE kind IN ('escrow_hold', 'charge_received')
  AND (
    order_id = {order_sql}
    OR checkout_group_id = {group_sql}
    OR idempotency_key IN ({hold_key}, {charge_key})
  )
LIMIT 1;
"""
    ledger = run_sql_script(script)
    if ledger.ok and ledger.rows:
        return True
    pay_script = f"""
SELECT 1
FROM public.payments
WHERE checkout_group_id = {group_sql}
  AND status = 'success'
LIMIT 1;
"""
    pay = run_sql_script(pay_script)
    return bool(pay.ok and pay.rows)


def _order_gross_ngwee(order_id: str) -> int:
    """Item subtotal the vendor's release is computed on (never the delivery fee).

    A vendor-funded coupon makes the order smaller: the vendor's gross is items −
    discount (commission was snapshotted on the discounted lines). A
    platform-funded discount is topped up into escrow at collection, so the
    vendor's gross stays the full item price.
    """
    order_sql = _sql_uuid(order_id, "order_id")
    script = f"""
SELECT (
  coalesce((SELECT sum(qty * unit_price_ngwee) FROM public.order_items
            WHERE order_id = {order_sql}), 0)
  - coalesce((SELECT CASE WHEN o.coupon_funder = 'vendor'
                       THEN o.coupon_discount_ngwee ELSE 0 END
              FROM public.orders o WHERE o.id = {order_sql}), 0)
)::text;
"""
    result = run_sql_script(script)
    return int(result.rows[0]) if result.ok and result.rows else 0


def _load_order_events(order_id: str) -> list[tuple[str | None, str, str | None, str]]:
    order_sql = _sql_uuid(order_id, "order_id")
    script = f"""
SELECT
  coalesce(from_status, ''),
  coalesce(to_status, ''),
  coalesce(actor::text, ''),
  created_at::text
FROM public.order_events
WHERE order_id = {order_sql}
ORDER BY created_at ASC, id ASC;
"""
    result = run_sql_script(script)
    if not result.ok:
        return []
    events: list[tuple[str | None, str, str | None, str]] = []
    for row in result.rows:
        parts = row.split("|", 3)
        if len(parts) != 4:
            continue
        from_status = parts[0] or None
        to_status = parts[1]
        actor = parts[2] or None
        created_at = parts[3]
        events.append((from_status, to_status, actor, created_at))
    return events


def _event_timestamps(
    events: list[tuple[str | None, str, str | None, str]],
) -> tuple[datetime | None, datetime | None, bool]:
    delivered_at: datetime | None = None
    shipped_at: datetime | None = None
    buyer_confirmed = False

    for from_status, to_status, actor, created_at_raw in events:
        created_at = _parse_timestamp(created_at_raw)

        if to_status == "shipped" and shipped_at is None and created_at is not None:
            shipped_at = created_at
        if to_status == "delivered" and delivered_at is None and created_at is not None:
            delivered_at = created_at
        if (
            from_status == "delivered"
            and to_status == "completed"
            and actor
            and actor != SYSTEM_ACTOR_ID
        ):
            buyer_confirmed = True

    return delivered_at, shipped_at, buyer_confirmed


def latest_dispatch_status(order_id: str) -> str | None:
    """Status of the order's most recent courier dispatch, or None if it has none.

    Raises ``ReleaseAccountingError`` when the lookup fails (callers hold).
    """
    order_sql = _sql_uuid(order_id, "order_id")
    script = f"""
SELECT coalesce((
  SELECT dr.status
  FROM public.dispatch_requests dr
  WHERE dr.order_id = {order_sql}
  ORDER BY dr.created_at DESC, dr.id DESC
  LIMIT 1
), 'none');
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise ReleaseAccountingError("dispatch_lookup_failed")
    status = result.rows[0]
    return None if status == "none" else status


def _has_open_dispute(order_id: str, *, excluding_dispute_id: str | None = None) -> bool | None:
    """Return dispute state, or None when the dispute table cannot be queried.

    ``None`` must be treated as a hold (fail-closed) by callers.
    """
    try:
        return order_has_open_dispute(order_id, excluding_dispute_id=excluding_dispute_id)
    except ReleaseAccountingError:
        return None


def compute_net_ngwee(*, gross_ngwee: int, commission_snapshot: dict[str, Any]) -> int:
    """Order gross minus purchase-time snapshot commission (integer-exact)."""
    # Keep the historical signature for callers; validation of snapshot completeness
    # happens at release time via ``compute_release_amounts``.
    commission = compute_order_commission(commission_snapshot)
    net = gross_ngwee - commission.commission_ngwee
    if net < 0:
        msg = "net vendor amount must not be negative"
        raise ValueError(msg)
    return net


def evaluate_release_rules(
    *,
    status: str,
    cod: bool,
    has_open_dispute: bool,
    already_released: bool,
    buyer_confirmed: bool,
    delivered_at: datetime | None,
    shipped_at: datetime | None,
    release_after_delivered_hours: int,
    release_after_shipped_days: int,
    now: datetime,
    delivery_pin_unverified: bool = False,
) -> tuple[ReleaseOutcome, str, str | None]:
    """Pure rule evaluation in priority order; returns (outcome, reason, rule)."""
    if already_released:
        return "already_released", "release_already_posted", None

    if cod:
        return "not_eligible", "cod_order", None

    if status not in RELEASE_ELIGIBLE_STATUSES:
        return "not_eligible", f"status_{status}", None

    if has_open_dispute:
        return "held", "dispute_open", None

    if buyer_confirmed:
        return "released", "buyer_confirm_received", "buyer_confirm"

    if delivered_at is not None:
        auto_deadline = delivered_at + timedelta(hours=release_after_delivered_hours)
        if now >= auto_deadline:
            return "released", "auto_after_delivered", "auto_delivered"

    has_delivered = delivered_at is not None
    if shipped_at is not None and not has_delivered:
        fallback_deadline = shipped_at + timedelta(days=release_after_shipped_days)
        if now >= fallback_deadline:
            if delivery_pin_unverified:
                # King 25 Dec: no automatic payment after 7 days without the buyer PIN;
                # the order goes to the admin queue (delivery_pin_admin_queue).
                return "held", "delivery_pin_unverified", None
            return "released", "shipped_fallback", "shipped_fallback"

    return "not_eligible", "timers_not_met", None


def _load_order_context(
    order_id: str, *, resolving_dispute_id: str | None = None
) -> _OrderContext | None:
    order_sql = _sql_uuid(order_id, "order_id")
    script = f"""
SELECT
  status,
  vendor_id::text,
  checkout_group_id::text,
  cod::text,
  delivery_fee_ngwee::text,
  commission_snapshot::text
FROM public.orders
WHERE id = {order_sql}
LIMIT 1;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return None

    parts = result.rows[0].split("|", 5)
    if len(parts) != 6:
        return None

    status, vendor_id, checkout_group_id, cod_raw, delivery_fee_raw, snapshot_raw = parts
    commission_snapshot: dict[str, Any]
    if snapshot_raw.strip():
        try:
            loaded = json.loads(snapshot_raw)
            commission_snapshot = loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            commission_snapshot = {}
    else:
        commission_snapshot = {}

    delivery_fee_ngwee = int(delivery_fee_raw)
    events = _load_order_events(order_id)
    delivered_at, shipped_at, buyer_confirmed = _event_timestamps(events)
    is_cod = cod_raw.lower() in {"t", "true", "1"}

    return _OrderContext(
        order_id=order_id,
        status=status,
        vendor_id=vendor_id,
        checkout_group_id=checkout_group_id,
        # psql -At renders boolean::text as 'true'/'false' (not 't'/'f').
        cod=is_cod,
        commission_snapshot=commission_snapshot,
        gross_ngwee=_order_gross_ngwee(order_id),
        delivery_fee_ngwee=delivery_fee_ngwee,
        has_open_dispute=_has_open_dispute(order_id, excluding_dispute_id=resolving_dispute_id),
        already_released=_already_released(order_id),
        # An admin resolving a dispute in the vendor's favour is the release decision,
        # so it stands in for the buyer confirmation (no waiting on the auto timers).
        buyer_confirmed=buyer_confirmed or resolving_dispute_id is not None,
        delivered_at=delivered_at,
        shipped_at=shipped_at,
        has_escrow_evidence=(
            True if is_cod else _has_escrow_ledger_evidence(order_id, checkout_group_id)
        ),
        delivery_pin_unverified=_delivery_pin_unverified(order_id),
    )


def _delivery_pin_unverified(order_id: str) -> bool:
    result = run_sql_script(
        "SELECT EXISTS (SELECT 1 FROM public.order_delivery_pins "
        f"WHERE order_id = {_sql_uuid(order_id, 'order_id')} AND verified_at IS NULL)::text;"
    )
    if not result.ok or not result.rows:
        # Fail closed: if we cannot tell, treat the PIN as unverified (hold, never pay).
        return True
    return result.rows[0] in {"t", "true"}


def _post_release(*, order_id: str, vendor_id: str, net_ngwee: int) -> str:
    posted = post_transaction(
        idempotency_key=release_idempotency_key(order_id),
        template=LedgerTemplate.RELEASE_TO_VENDOR,
        order_id=order_id,
        net_ngwee=net_ngwee,
        vendor_id=vendor_id,
    )
    return posted.id


def evaluate_and_release(
    service_client: ServiceRoleClient,
    order_id: str,
    *,
    now: datetime | None = None,
    resolving_dispute_id: str | None = None,
) -> ReleaseResult:
    """Evaluate escrow release rules for one order and post at most one release transaction.

    ``resolving_dispute_id`` is set only by the admin dispute resolver: that dispute no
    longer holds the release (it is being closed by this very decision) and the admin
    decision counts as the buyer confirmation. Any other open dispute still holds.
    """
    _ = service_client
    context = _load_order_context(order_id, resolving_dispute_id=resolving_dispute_id)
    if context is None:
        return ReleaseResult(
            order_id=order_id,
            outcome="not_eligible",
            reason="order_not_found",
        )

    effective_now = now or datetime.now(UTC)
    if effective_now.tzinfo is None:
        effective_now = effective_now.replace(tzinfo=UTC)

    delivered_hours = _read_config_int(
        "release_after_delivered_hours",
        DEFAULT_RELEASE_AFTER_DELIVERED_HOURS,
    )
    shipped_days = _read_config_int(
        "release_after_shipped_days",
        DEFAULT_RELEASE_AFTER_SHIPPED_DAYS,
    )

    # Already-released wins over cancel/refund blocks so retries stay idempotent
    # after a successful release (including post-release clawback refunds).
    if context.already_released:
        return ReleaseResult(
            order_id=order_id,
            outcome="already_released",
            reason="release_already_posted",
        )

    if not context.cod and not context.has_escrow_evidence:
        return ReleaseResult(
            order_id=order_id,
            outcome="not_eligible",
            reason="unpaid",
        )

    blocked = release_blocked_reason(status=context.status, order_id=order_id)
    if blocked is not None:
        return ReleaseResult(
            order_id=order_id,
            outcome="not_eligible",
            reason=blocked,
        )

    # Fail closed when dispute status is unknown — never release while we cannot
    # prove the order is undisputed.
    if context.has_open_dispute is None:
        return ReleaseResult(
            order_id=order_id,
            outcome="held",
            reason="dispute_lookup_failed",
        )

    outcome, reason, rule = evaluate_release_rules(
        status=context.status,
        cod=context.cod,
        has_open_dispute=context.has_open_dispute,
        already_released=context.already_released,
        buyer_confirmed=context.buyer_confirmed,
        delivered_at=context.delivered_at,
        shipped_at=context.shipped_at,
        release_after_delivered_hours=delivered_hours,
        release_after_shipped_days=shipped_days,
        now=effective_now,
        delivery_pin_unverified=context.delivery_pin_unverified,
    )

    if outcome != "released":
        return ReleaseResult(
            order_id=order_id,
            outcome=outcome,
            reason=reason,
            rule=rule,
        )

    if context.status == "shipped":
        try:
            dispatch_status = latest_dispatch_status(order_id)
        except ReleaseAccountingError:
            return ReleaseResult(
                order_id=order_id,
                outcome="held",
                reason="dispatch_lookup_failed",
            )
        if dispatch_status in UNDELIVERED_DISPATCH_STATUSES:
            return ReleaseResult(
                order_id=order_id,
                outcome="held",
                reason=f"dispatch_{dispatch_status}",
            )

    # Partial item PRE_RELEASE refunds drain only the returned slice; release the
    # remaining escrow (never the original full-order gross) so kept items reach
    # the vendor. Full refunds leave remaining ≤ 0 and stay blocked above.
    release_gross_ngwee = context.gross_ngwee
    release_snapshot = context.commission_snapshot
    delivery_capture_ngwee = context.delivery_fee_ngwee
    if delivery_capture_ngwee > 0:
        try:
            if delivery_fee_already_captured(order_id):
                delivery_capture_ngwee = 0
        except ReleaseAccountingError:
            return ReleaseResult(
                order_id=order_id,
                outcome="held",
                reason="ledger_lookup_failed",
            )
    try:
        has_refund_remainder = order_has_refund_remainder(order_id)
    except ReleaseAccountingError:
        return ReleaseResult(
            order_id=order_id,
            outcome="held",
            reason="ledger_lookup_failed",
        )
    if has_refund_remainder:
        # One ledger read (strict: a failed lookup holds the release). Retry after a
        # crash mid-release: the first attempt's commission/fee captures are already
        # out of escrow, so add them back to rebuild the escrow it saw. The vendor
        # gross (and commission computed on it) is then identical, instead of
        # shrinking and stranding the difference in escrow.
        try:
            remaining, prior_commission, prior_fee = release_remainder_snapshot(order_id)
        except ReleaseAccountingError:
            return ReleaseResult(
                order_id=order_id,
                outcome="held",
                reason="ledger_lookup_failed",
            )
        if remaining <= 0:
            return ReleaseResult(
                order_id=order_id,
                outcome="not_eligible",
                reason="order_refunded",
            )
        remaining += prior_commission + prior_fee
        if prior_fee > 0:
            delivery_capture_ngwee = context.delivery_fee_ngwee
        # The uncaptured delivery fee is still in escrow; it is platform revenue,
        # so take it out of the remainder before the vendor's share is computed.
        # A lane-1 item return already refunded the fee to the customer: that
        # part is gone from escrow and must not be captured out of the vendor's items.
        if delivery_capture_ngwee > 0:
            try:
                refunded_fee = delivery_fee_refunded_ngwee(order_id)
            except ReleaseAccountingError:
                return ReleaseResult(
                    order_id=order_id,
                    outcome="held",
                    reason="refund_lookup_failed",
                )
            delivery_capture_ngwee = max(0, delivery_capture_ngwee - refunded_fee)
        delivery_capture_ngwee = min(delivery_capture_ngwee, remaining)
        release_gross_ngwee = remaining - delivery_capture_ngwee
        release_snapshot = scale_commission_snapshot_for_gross(
            context.commission_snapshot,
            target_gross_ngwee=release_gross_ngwee,
            original_gross_ngwee=context.gross_ngwee,
        )

    # Capture platform commission from the immutable purchase-time snapshot BEFORE
    # releasing the vendor's net (mirrors COD capture-then-release). With PR #274
    # posting CHARGE_RECEIVED at collection, escrow holds the full gross; this
    # drains commission to commission_revenue and the delivery fee to
    # delivery_revenue so the lifecycle balances exactly:
    #   charge(−items−fee) + capture(+commission) + delivery(+fee) + release(+net) = 0.
    # Idempotent per order via the release-scoped key (distinct from the release key),
    # so a sweeper re-run never double-captures; a free/0% order posts no capture leg.
    # Fail-closed: invalid snapshot or ledger errors raise — never mark released.
    try:
        amounts = compute_release_amounts(
            order_id=order_id,
            gross_ngwee=release_gross_ngwee,
            commission_snapshot=release_snapshot,
        )
    except ReleaseAccountingError:
        return ReleaseResult(
            order_id=order_id,
            outcome="not_eligible",
            reason="invalid_commission_snapshot",
        )

    # D17 single-drain: claim escrow exclusively before capture/release so a
    # concurrent refund cannot also PRE_RELEASE-drain the same gross.
    try:
        claim_release_gate(order_id)
    except OrderMoneyGateError as exc:
        if exc.code == "order_refunded":
            return ReleaseResult(
                order_id=order_id,
                outcome="not_eligible",
                reason="order_refunded",
            )
        return ReleaseResult(
            order_id=order_id,
            outcome="not_eligible",
            reason=exc.code,
        )

    capture_order_commission(
        order_id=order_id,
        commission_snapshot=release_snapshot,
        idempotency_key_prefix=release_idempotency_key(order_id),
    )
    capture_order_delivery_fee(
        order_id=order_id,
        delivery_fee_ngwee=delivery_capture_ngwee,
    )
    # Vendor "free delivery" / automatic free delivery: book the fee the
    # customer did not pay to delivery_revenue (vendor payable or commission).
    post_order_delivery_funding(order_id=order_id)
    transaction_id = (
        _post_release(
            order_id=order_id,
            vendor_id=context.vendor_id,
            net_ngwee=amounts.net_ngwee,
        )
        if amounts.net_ngwee > 0
        else None
    )
    # Convergeo Points hook: earns now if the return window has also passed,
    # otherwise the points sweep picks it up later. Never raises.
    try_award_after_release(order_id)
    return ReleaseResult(
        order_id=order_id,
        outcome="released",
        reason=reason,
        rule=rule,
        transaction_id=transaction_id,
        net_ngwee=amounts.net_ngwee,
    )


def _list_release_candidate_ids() -> list[str]:
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(RELEASE_ELIGIBLE_STATUSES))
    script = f"""
SELECT id::text
FROM public.orders
WHERE status IN ({statuses_sql})
  AND cod = false
ORDER BY created_at ASC;
"""
    result = run_sql_script(script)
    if not result.ok:
        return []
    return result.rows


def sweep_escrow_releases(
    service_client: ServiceRoleClient,
    *,
    now: datetime | None = None,
) -> ReleaseSweepResult:
    """Sweep release-eligible orders; idempotent under overlap via ledger idempotency keys."""
    _ = service_client
    order_ids = _list_release_candidate_ids()

    released = 0
    held = 0
    already_released = 0
    not_eligible = 0

    for order_id in order_ids:
        result = evaluate_and_release(service_client, order_id, now=now)
        if result.outcome == "released":
            released += 1
        elif result.outcome == "held":
            held += 1
        elif result.outcome == "already_released":
            already_released += 1
        else:
            not_eligible += 1

    return ReleaseSweepResult(
        scanned=len(order_ids),
        released=released,
        held=held,
        already_released=already_released,
        not_eligible=not_eligible,
    )
