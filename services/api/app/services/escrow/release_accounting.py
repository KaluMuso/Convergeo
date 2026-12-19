"""Release-side payment accounting contract helpers.

Purchase-time ``orders.commission_snapshot`` is the sole source of commission at
escrow release. Present-day ``commission_rates`` must never be consulted here.

Lifecycle (prepaid product / service / event):

  CHARGE_RECEIVED (−escrow gross)
  → COMMISSION_CAPTURE (+escrow commission / −commission_revenue)
  → RELEASE_TO_VENDOR (+escrow net / −vendor_payable)

Invariant: ``commission_ngwee + net_ngwee == gross_ngwee`` (integer ngwee;
commission uses floor ``(gross * bps) // 10_000``). After the three posts,
escrow for the order nets to zero.

COD collects via ``cod_collected`` then the same capture→release pair with
``cod-commission-*`` / ``cod-release-*`` keys (unchanged by this module).

Delivery fee: escrow holds items + delivery fee, but the platform books and pays
the courier (D16), so the fee is captured to ``delivery_revenue`` with
``DELIVERY_FEE_CAPTURE`` (key ``delivery-fee-<order_id>``, shared by the prepaid
and COD paths) and the vendor's release gross is the item subtotal only:

  charge(−items−fee) + capture(+commission) + delivery(+fee) + release(+net) = 0

Fail-closed: invalid snapshots, active refunds, and ledger posting errors must
never silently mark escrow released. Retries are idempotent via ledger keys.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.services.commissions.engine import compute_order_commission, parse_snapshot_lines
from app.services.db import SqlResult
from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate
from app.services.orders.audit import order_row_share_lock_sql, run_sql_script, sql_literal
from app.services.refunds.constants import ACTIVE_REFUND_STATUSES


def scale_commission_snapshot_for_gross(
    snapshot: Mapping[str, Any],
    *,
    target_gross_ngwee: int,
    original_gross_ngwee: int,
) -> dict[str, Any]:
    """Scale purchase-time line totals to fit a remainder-release gross.

    Used when a partial PRE_RELEASE refund left escrow: release must capture
    commission and net against ``target_gross_ngwee`` only, never the original
    order gross. Integer floor with last-line remainder absorption.
    """
    if target_gross_ngwee <= 0:
        return {"lines": []}
    lines = parse_snapshot_lines(snapshot)
    if not lines:
        return {"lines": []}
    if original_gross_ngwee <= 0 or target_gross_ngwee >= original_gross_ngwee:
        return {"lines": [dict(line) for line in lines]}

    scaled: list[dict[str, Any]] = []
    allocated = 0
    last_index = len(lines) - 1
    for index, line in enumerate(lines):
        line_total = int(line.get("line_total_ngwee", 0))
        if index == last_index:
            new_total = max(0, target_gross_ngwee - allocated)
        else:
            new_total = (line_total * target_gross_ngwee) // original_gross_ngwee
            allocated += new_total
        scaled.append({**line, "line_total_ngwee": new_total})
    return {"lines": scaled}


REFUND_LEDGER_KINDS = frozenset({"refund_lane1", "refund_lane2"})

OPEN_DISPUTE_STATUSES = frozenset({"open", "vendor_responded", "under_review"})


class ReleaseAccountingError(ValueError):
    """Release blocked by an accounting invariant (fail-closed)."""


@dataclass(frozen=True, slots=True)
class ReleaseAccountingAmounts:
    """Gross / commission / net for one order at release time."""

    order_id: str
    gross_ngwee: int
    commission_ngwee: int
    net_ngwee: int

    def __post_init__(self) -> None:
        if self.gross_ngwee < 0 or self.commission_ngwee < 0 or self.net_ngwee < 0:
            msg = "release accounting amounts must be non-negative ngwee"
            raise ReleaseAccountingError(msg)
        if self.commission_ngwee + self.net_ngwee != self.gross_ngwee:
            msg = (
                "commission + net must equal gross "
                f"({self.commission_ngwee} + {self.net_ngwee} != {self.gross_ngwee})"
            )
            raise ReleaseAccountingError(msg)


@dataclass(frozen=True, slots=True)
class OrderReleaseLedgerSummary:
    """Ledger-observed release accounting for one order (reconciliation)."""

    order_id: str
    charge_received_ngwee: int
    commission_captured_ngwee: int
    vendor_released_ngwee: int
    refund_drained_ngwee: int
    delivery_fee_captured_ngwee: int = 0
    # Escrow refilled by event_advance_recovery (cancelled event with an advance).
    advance_recovered_ngwee: int = 0

    @property
    def expected_net_after_commission(self) -> int:
        return (
            self.charge_received_ngwee
            - self.commission_captured_ngwee
            - self.delivery_fee_captured_ngwee
        )

    @property
    def balanced(self) -> bool:
        """True when charge − commission − delivery − release − refunds nets to zero."""
        return (
            self.charge_received_ngwee
            - self.commission_captured_ngwee
            - self.delivery_fee_captured_ngwee
            - self.vendor_released_ngwee
            - self.refund_drained_ngwee
            + self.advance_recovered_ngwee
            == 0
        )


def commission_snapshot_is_usable(
    snapshot: Mapping[str, Any] | None,
    *,
    gross_ngwee: int,
) -> bool:
    """Return True when the purchase-time snapshot is complete enough for release.

    Zero-gross orders may carry an empty snapshot. Positive-gross orders require
    at least one parseable line with integer ``rate_bps`` and ``line_total_ngwee``.
    Explicit ``rate_bps: 0`` lines (free / 0%) are valid.
    """
    if gross_ngwee < 0:
        return False
    if gross_ngwee == 0:
        return True
    if not isinstance(snapshot, Mapping):
        return False
    lines = parse_snapshot_lines(snapshot)
    if not lines:
        return False
    for line in lines:
        rate = line.get("rate_bps")
        if not isinstance(rate, int) or rate < 0:
            return False
        if "line_total_ngwee" not in line:
            return False
        try:
            line_total = int(line["line_total_ngwee"])
        except (TypeError, ValueError):
            return False
        if line_total < 0:
            return False
    return True


def require_usable_commission_snapshot(
    snapshot: Mapping[str, Any] | None,
    *,
    gross_ngwee: int,
) -> None:
    """Raise ``ReleaseAccountingError`` when the snapshot cannot drive release math."""
    if not commission_snapshot_is_usable(snapshot, gross_ngwee=gross_ngwee):
        raise ReleaseAccountingError("invalid_commission_snapshot")


def compute_release_amounts(
    *,
    order_id: str,
    gross_ngwee: int,
    commission_snapshot: Mapping[str, Any],
) -> ReleaseAccountingAmounts:
    """Derive net vendor payout from purchase-time snapshot only (integer ngwee)."""
    require_usable_commission_snapshot(commission_snapshot, gross_ngwee=gross_ngwee)
    commission = compute_order_commission(commission_snapshot)
    net = gross_ngwee - commission.commission_ngwee
    if net < 0:
        raise ReleaseAccountingError("net vendor amount must not be negative")
    return ReleaseAccountingAmounts(
        order_id=order_id,
        gross_ngwee=gross_ngwee,
        commission_ngwee=commission.commission_ngwee,
        net_ngwee=net,
    )


def _sql_uuid(value: str) -> str:
    return f"'{value}'::uuid"


def _require_count_row(result: SqlResult, *, error_code: str) -> int:
    """Parse a ``count(*)::text`` row; raise on lookup failure (fail-closed)."""
    if not result.ok or not result.rows:
        raise ReleaseAccountingError(error_code)
    try:
        return int(result.rows[0])
    except (TypeError, ValueError) as exc:
        raise ReleaseAccountingError(error_code) from exc


def order_has_active_refund(order_id: str) -> bool:
    """True when a pending/processing/completed refund row exists for the order.

    Raises ``ReleaseAccountingError`` when the refund table cannot be queried so
    callers fail closed instead of treating the order as clear of refunds.
    """
    order_sql = _sql_uuid(order_id)
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(ACTIVE_REFUND_STATUSES))
    script = f"""
SELECT count(*)::text
FROM public.refunds
WHERE order_id = {order_sql}
  AND status IN ({statuses_sql});
"""
    result = run_sql_script(script)
    return _require_count_row(result, error_code="refund_lookup_failed") > 0


def order_has_refund_ledger(order_id: str) -> bool:
    """True when a pre-release refund ledger drain was posted for the order.

    Raises ``ReleaseAccountingError`` when the ledger cannot be queried.
    """
    order_sql = _sql_uuid(order_id)
    kinds_sql = ", ".join(sql_literal(kind) for kind in sorted(REFUND_LEDGER_KINDS))
    script = f"""
SELECT count(*)::text
FROM public.ledger_transactions
WHERE order_id = {order_sql}
  AND kind IN ({kinds_sql});
"""
    result = run_sql_script(script)
    return _require_count_row(result, error_code="refund_lookup_failed") > 0


def remaining_escrow_ngwee(order_id: str) -> int:
    """Escrow still held after charge − commission − delivery − release − refund drains."""
    summary = summarize_order_release_ledger(order_id)
    return (
        summary.charge_received_ngwee
        - summary.commission_captured_ngwee
        - summary.delivery_fee_captured_ngwee
        - summary.vendor_released_ngwee
        - summary.refund_drained_ngwee
        + summary.advance_recovered_ngwee
    )


ESCROW_RELEASE_EXCEEDS_HELD = "escrow_release_exceeds_held"


def manual_release_guard_sql(
    order_id: str, amount_ngwee: int, *, replay_key: str | None = None
) -> str:
    """``precondition_sql`` for a manual escrow release: lock + authoritative re-check.

    Takes the same per-order ``order_escrow`` advisory lock the other escrow money
    paths use, then recomputes the held escrow INSIDE the posting transaction and
    aborts it when ``amount_ngwee`` exceeds it. A read in the router is only advisory:
    two concurrent releases that each fit alone would otherwise both pass.

    ``replay_key``: a release already posted under this idempotency key is a retry, which
    posts nothing, so it is not judged against the (already reduced) held escrow.
    """
    order_sql = _sql_uuid(order_id)
    replay_sql = (
        f"""IF EXISTS (SELECT 1 FROM public.ledger_transactions
             WHERE idempotency_key = {sql_literal(replay_key)}) THEN
    RETURN;
  END IF;
  """
        if replay_key
        else ""
    )
    return f"""
{order_row_share_lock_sql(order_sql)}
SELECT pg_advisory_xact_lock(hashtext('order_escrow:' || {order_sql}::text));
DO $release_guard$
DECLARE
  v_held bigint;
BEGIN
  {replay_sql}SELECT
      coalesce(sum(CASE WHEN lt.kind IN (
        'charge_received', 'escrow_hold', 'cod_receivable_opened', 'coupon_funding'
      ) THEN abs(lp.amount_ngwee) ELSE 0 END), 0)
    - coalesce(sum(CASE WHEN lt.kind IN (
        'commission_capture', 'delivery_fee_capture', 'release_to_vendor'
      ) THEN abs(lp.amount_ngwee) ELSE 0 END), 0)
    - coalesce(sum(CASE WHEN lt.kind IN ('refund_lane1', 'refund_lane2', 'refund_reversal')
        THEN lp.amount_ngwee ELSE 0 END), 0)
    + coalesce(sum(CASE WHEN lt.kind = 'event_advance_recovery'
        THEN abs(lp.amount_ngwee) ELSE 0 END), 0)
  INTO v_held
  FROM public.ledger_transactions lt
  INNER JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
  INNER JOIN public.ledger_accounts la ON la.id = lp.account_id
  WHERE lt.order_id = {order_sql}
    AND la.kind = 'escrow';

  IF v_held < {int(amount_ngwee)} THEN
    RAISE EXCEPTION '{ESCROW_RELEASE_EXCEEDS_HELD}' USING ERRCODE = 'P0001';
  END IF;
END
$release_guard$;
"""


def release_remainder_snapshot(order_id: str) -> tuple[int, int, int]:
    """(remaining escrow now, commission captured, delivery fee captured) in ONE read.

    Release posts commission, delivery fee and vendor net as separate ledger
    transactions. On a retry after a crash between them, callers add the prior
    captures back to the remainder to rebuild the escrow the FIRST attempt saw, so
    the vendor gross is not recomputed from an already-reduced remainder. All three
    numbers come from a single ledger read so a concurrent sweep cannot skew them,
    and a failed lookup raises (fail closed) instead of reading as zeros.
    """
    summary = summarize_order_release_ledger(order_id, strict=True)
    remaining = (
        summary.charge_received_ngwee
        - summary.commission_captured_ngwee
        - summary.delivery_fee_captured_ngwee
        - summary.vendor_released_ngwee
        - summary.refund_drained_ngwee
        + summary.advance_recovered_ngwee
    )
    return remaining, summary.commission_captured_ngwee, summary.delivery_fee_captured_ngwee


def delivery_fee_capture_idempotency_key(order_id: str) -> str:
    """One delivery-fee capture per order, shared by prepaid release and COD."""
    return f"delivery-fee-{order_id}"


def delivery_fee_already_captured(order_id: str) -> bool:
    """True when the order's delivery fee already moved to ``delivery_revenue``.

    Raises ``ReleaseAccountingError`` when the ledger cannot be queried.
    """
    key_sql = sql_literal(delivery_fee_capture_idempotency_key(order_id))
    script = f"""
SELECT count(*)::text
FROM public.ledger_transactions
WHERE idempotency_key = {key_sql};
"""
    result = run_sql_script(script)
    return _require_count_row(result, error_code="ledger_lookup_failed") > 0


def delivery_fee_refunded_ngwee(order_id: str) -> int:
    """Delivery fee already handed back to the customer by PRE_RELEASE lane-1 refunds.

    A lane-1 item return refunds the item plus the delivery fee out of escrow, so
    that fee is no longer in escrow for ``delivery_revenue``. Failed refunds were
    reversed (fee back in escrow) and are not counted. Lane 2 never refunds the
    fee. Raises ``ReleaseAccountingError`` when the lookup fails (callers hold).
    """
    order_sql = _sql_uuid(order_id)
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(ACTIVE_REFUND_STATUSES))
    script = f"""
SELECT coalesce(sum(
  CASE WHEN (breakdown->>'delivery_fee_ngwee') ~ '^[0-9]+$'
    THEN (breakdown->>'delivery_fee_ngwee')::bigint ELSE 0 END
), 0)::text
FROM public.refunds
WHERE order_id = {order_sql}
  AND lane = 1
  AND coalesce(breakdown->>'phase', '') = 'pre_release'
  AND status IN ({statuses_sql});
"""
    result = run_sql_script(script)
    return _require_count_row(result, error_code="refund_lookup_failed")


def delivery_revenue_held_ngwee(order_id: str) -> int:
    """Delivery fee this order still holds in ``delivery_revenue`` (captured − refunded).

    Raises ``ReleaseAccountingError`` when the ledger cannot be queried.
    """
    order_sql = _sql_uuid(order_id)
    script = f"""
SELECT (-coalesce(sum(lp.amount_ngwee), 0))::text
FROM public.ledger_transactions lt
INNER JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
INNER JOIN public.ledger_accounts la ON la.id = lp.account_id
WHERE lt.order_id = {order_sql}
  AND la.kind = 'delivery_revenue';
"""
    result = run_sql_script(script)
    return max(0, _require_count_row(result, error_code="ledger_lookup_failed"))


def capture_order_delivery_fee(*, order_id: str, delivery_fee_ngwee: int) -> str | None:
    """Post escrow → delivery_revenue for the order's delivery fee (idempotent).

    Returns the ledger transaction id, or None when there is no fee (pickup,
    free delivery). Ledger errors propagate (fail-closed: no vendor release).
    """
    if delivery_fee_ngwee <= 0:
        return None
    posted = post_transaction(
        idempotency_key=delivery_fee_capture_idempotency_key(order_id),
        template=LedgerTemplate.DELIVERY_FEE_CAPTURE,
        order_id=order_id,
        delivery_fee_ngwee=delivery_fee_ngwee,
    )
    return posted.id


def delivery_funding_idempotency_key(order_id: str) -> str:
    """One funding leg per order, shared by the prepaid release and COD paths."""
    return f"delivery-funding-{order_id}"


def post_order_delivery_funding(*, order_id: str) -> str | None:
    """Book a vendor- or platform-funded delivery fee to delivery_revenue (idempotent).

    Logistics phase 1: when the customer paid no delivery fee because the vendor
    offered free delivery (``delivery_funding='vendor'``) the fee is charged to
    the vendor payable; when the automatic rule waived it
    (``'platform'``) it is reclassified out of commission revenue. Either way the
    ledger stays balanced and delivery_revenue carries the full delivery cost.
    ``customer`` / ``vendor_self`` orders post nothing. Ledger or lookup errors
    raise (fail closed: the caller must not report the release as complete).
    """
    order_sql = _sql_uuid(order_id)
    result = run_sql_script(
        "SELECT delivery_funding || '|' || delivery_funded_ngwee::text || '|' || "
        "vendor_id::text || '|' || fulfilment "
        f"FROM public.orders WHERE id = {order_sql};"
    )
    if not result.ok or not result.rows:
        raise ReleaseAccountingError("delivery_funding_lookup_failed")
    funding, funded_raw, vendor_id, fulfilment = result.rows[0].split("|")
    funded = int(funded_raw)
    if fulfilment != "delivery" or funded <= 0 or funding not in {"vendor", "platform"}:
        return None
    if funding == "vendor":
        posted = post_transaction(
            idempotency_key=delivery_funding_idempotency_key(order_id),
            template=LedgerTemplate.DELIVERY_FEE_VENDOR_CHARGE,
            order_id=order_id,
            funded_ngwee=funded,
            vendor_id=vendor_id,
        )
    else:
        subsidy = platform_subsidy_cap_ngwee(order_id=order_id, funded_ngwee=funded)
        if subsidy <= 0:
            return None
        posted = post_transaction(
            idempotency_key=delivery_funding_idempotency_key(order_id),
            template=LedgerTemplate.DELIVERY_FEE_PLATFORM_SUBSIDY,
            order_id=order_id,
            funded_ngwee=subsidy,
        )
    return posted.id


def platform_subsidy_cap_ngwee(*, order_id: str, funded_ngwee: int) -> int:
    """Commission that may still fund this order's automatic free delivery (ngwee).

    Checkout decides eligibility once for the whole basket (all vendor orders of
    the checkout group): waived fees <= share_bps of the *basket* commission. If a
    sibling order is later cancelled or refunded, its commission is never earned,
    so booking the full waived fee here could debit more from commission_revenue
    than the rule allows. Cap at release instead of re-pricing on cancel:

        budget = net commission captured across the basket's orders (this order's
                 own commission is captured just before this call)
                 * share_bps // 10_000
                 - subsidy already reclassified for sibling orders
        subsidy = clamp(budget, 0, funded_ngwee)

    Integer ngwee only (floor division). Conservative by design: when a sibling
    has not released yet its commission is not counted, so the subsidy can be
    lower than the waived fee but never above the rule. The unfunded remainder is
    simply not reclassified (the customer is never re-charged).
    """
    from app.services.logistics.delivery_pricing import (
        BPS_DENOMINATOR,
        DEFAULT_AUTO_FREE_COMMISSION_SHARE_BPS,
    )

    if funded_ngwee <= 0:
        return 0
    order_sql = _sql_uuid(order_id)
    funding_prefix = sql_literal(delivery_funding_idempotency_key("") + "%")
    script = f"""
WITH basket AS (
  SELECT o.id FROM public.orders o
  WHERE o.checkout_group_id = (
    SELECT checkout_group_id FROM public.orders WHERE id = {order_sql}
  )
), commission AS (
  SELECT lt.order_id, lt.idempotency_key, lp.amount_ngwee
  FROM public.ledger_transactions lt
  INNER JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
  INNER JOIN public.ledger_accounts la ON la.id = lp.account_id
  WHERE lt.order_id IN (SELECT id FROM basket) AND la.kind = 'commission_revenue'
)
SELECT
  (-coalesce(sum(amount_ngwee) FILTER (
     WHERE idempotency_key NOT LIKE {funding_prefix}), 0))::text
  || '|' ||
  coalesce(sum(amount_ngwee) FILTER (
     WHERE idempotency_key LIKE {funding_prefix} AND order_id <> {order_sql}), 0)::text
  || '|' ||
  coalesce((
    SELECT value #>> '{{}}' FROM public.platform_config
    WHERE key = 'auto_free_delivery_commission_share_bps'
      AND (value #>> '{{}}') ~ '^[0-9]+$'
  ), '{DEFAULT_AUTO_FREE_COMMISSION_SHARE_BPS}')
FROM commission;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise ReleaseAccountingError("delivery_subsidy_lookup_failed")
    captured_raw, sibling_raw, share_raw = result.rows[0].split("|")
    captured = max(0, int(captured_raw))
    sibling_subsidy = max(0, int(sibling_raw))
    share_bps = min(int(share_raw), BPS_DENOMINATOR)
    budget = captured * share_bps // BPS_DENOMINATOR - sibling_subsidy
    return max(0, min(funded_ngwee, budget))


def order_has_refund_remainder(order_id: str) -> bool:
    """True when a partial PRE_RELEASE refund left escrow for the vendor.

    Requires a refund ledger drain (not merely a refunds row) and positive
    remaining escrow. Full-order refunds and in-flight refunds with no ledger
    yet stay blocked. Strict: a failed ledger read raises ``ReleaseAccountingError``
    (callers hold) instead of reading as zeros and falling into the full-gross path.
    """
    summary = summarize_order_release_ledger(order_id, strict=True)
    remaining = (
        summary.charge_received_ngwee
        - summary.commission_captured_ngwee
        - summary.delivery_fee_captured_ngwee
        - summary.vendor_released_ngwee
        - summary.refund_drained_ngwee
        + summary.advance_recovered_ngwee
    )
    return summary.refund_drained_ngwee > 0 and remaining > 0


def order_is_refund_blocked(order_id: str) -> bool:
    """True when an active refund row or refund ledger drain blocks vendor release.

    Partial item-scoped PRE_RELEASE refunds drain only the returned slice; the
    remainder must still release to the vendor. Full refunds (remaining ≤ 0) and
    refund-in-flight with no ledger drain yet stay blocked.

    Propagates ``ReleaseAccountingError`` on lookup failure (fail-closed).
    """
    if not (order_has_active_refund(order_id) or order_has_refund_ledger(order_id)):
        return False
    if order_has_refund_remainder(order_id):
        return False
    return True


def order_has_open_dispute(order_id: str, *, excluding_dispute_id: str | None = None) -> bool:
    """True when an open / in-review dispute exists for the order.

    ``excluding_dispute_id`` ignores the one dispute an admin is resolving right now,
    so its own "release to vendor" / partial-remainder release is not held by the
    dispute that is being closed. Any OTHER open dispute still holds.

    Raises ``ReleaseAccountingError`` when disputes cannot be queried so release
    cannot proceed as if the order were undisputed.
    """
    order_sql = _sql_uuid(order_id)
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(OPEN_DISPUTE_STATUSES))
    exclude_sql = f"\n  AND id <> {_sql_uuid(excluding_dispute_id)}" if excluding_dispute_id else ""
    script = f"""
SELECT count(*)::text
FROM public.disputes
WHERE order_id = {order_sql}
  AND status IN ({statuses_sql}){exclude_sql};
"""
    result = run_sql_script(script)
    return _require_count_row(result, error_code="dispute_lookup_failed") > 0


def release_blocked_reason(*, status: str, order_id: str) -> str | None:
    """Return a blocking reason code, or None when release accounting may proceed.

    Cancel / refund blocks only. Open disputes are evaluated separately so they
    keep the ``held`` outcome (not ``not_eligible``). Refund-table / ledger lookup
    failures surface as ``refund_lookup_failed`` rather than silent clearance.
    """
    if status == "cancelled":
        return "order_cancelled"
    try:
        if order_is_refund_blocked(order_id):
            return "order_refunded"
    except ReleaseAccountingError as exc:
        return str(exc) if str(exc) else "refund_lookup_failed"
    return None


def summarize_order_release_ledger(
    order_id: str, *, strict: bool = False
) -> OrderReleaseLedgerSummary:
    """Aggregate charge / commission / release / refund legs for reconciliation.

    ``strict`` raises ``ReleaseAccountingError`` on a failed/garbled lookup instead
    of returning zeros (money callers must not act on a silent zero summary).
    """
    order_sql = _sql_uuid(order_id)
    script = f"""
SELECT
  coalesce(sum(CASE WHEN lt.kind IN (
      'charge_received', 'escrow_hold', 'cod_receivable_opened', 'coupon_funding'
    ) THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'commission_capture'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'release_to_vendor'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  -- Signed escrow legs: refund drains are debits (+); a refund_reversal (payout
  -- definitively failed, C5) is the matching credit (−), netting the drain to 0.
  coalesce(sum(CASE WHEN lt.kind IN ('refund_lane1', 'refund_lane2', 'refund_reversal')
    THEN lp.amount_ngwee ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'delivery_fee_capture'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'event_advance_recovery'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text
FROM public.ledger_transactions lt
INNER JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
INNER JOIN public.ledger_accounts la ON la.id = lp.account_id
WHERE lt.order_id = {order_sql}
  AND la.kind = 'escrow';
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        if strict:
            raise ReleaseAccountingError("ledger_lookup_failed")
        return OrderReleaseLedgerSummary(
            order_id=order_id,
            charge_received_ngwee=0,
            commission_captured_ngwee=0,
            vendor_released_ngwee=0,
            refund_drained_ngwee=0,
        )
    # Each CASE sums |escrow legs|; charge/cod credit escrow once per txn so abs
    # equals the economic amount. Commission/delivery/release debit escrow — abs likewise.
    parts = result.rows[0].split("|")
    if len(parts) != 6:
        if strict:
            raise ReleaseAccountingError("ledger_lookup_failed")
        return OrderReleaseLedgerSummary(
            order_id=order_id,
            charge_received_ngwee=0,
            commission_captured_ngwee=0,
            vendor_released_ngwee=0,
            refund_drained_ngwee=0,
        )
    return OrderReleaseLedgerSummary(
        order_id=order_id,
        charge_received_ngwee=int(parts[0]),
        commission_captured_ngwee=int(parts[1]),
        vendor_released_ngwee=int(parts[2]),
        refund_drained_ngwee=int(parts[3]),
        delivery_fee_captured_ngwee=int(parts[4]),
        advance_recovered_ngwee=int(parts[5]),
    )


def build_release_accounting_day_totals(*, report_date: str) -> dict[str, int]:
    """Day-scoped escrow release totals for the daily reconciliation summary.

    ``report_date`` is an ISO date (UTC day). Totals are absolute escrow-leg
    amounts so gross, commission, delivery fee and net are directly comparable
    (commission + delivery fee + vendor net = gross for fully settled orders).
    """
    day_sql = sql_literal(report_date)
    script = f"""
SELECT
  coalesce(sum(CASE WHEN lt.kind IN (
      'charge_received', 'escrow_hold', 'cod_receivable_opened', 'coupon_funding'
    ) THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'commission_capture'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'release_to_vendor'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'delivery_fee_capture'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text,
  coalesce(sum(CASE WHEN lt.kind = 'event_advance_recovery'
    THEN abs(lp.amount_ngwee) ELSE 0 END), 0)::text
FROM public.ledger_transactions lt
INNER JOIN public.ledger_postings lp ON lp.transaction_id = lt.id
INNER JOIN public.ledger_accounts la ON la.id = lp.account_id
WHERE la.kind = 'escrow'
  AND lt.created_at >= ({day_sql}::date)::timestamptz
  AND lt.created_at < (({day_sql}::date) + 1)::timestamptz;
"""
    empty = {
        "gross_collected_ngwee": 0,
        "commission_captured_ngwee": 0,
        "vendor_released_ngwee": 0,
        "delivery_fee_captured_ngwee": 0,
        "advance_recovered_ngwee": 0,
    }
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        return empty
    parts = result.rows[0].split("|")
    if len(parts) != 5:
        return empty
    return {
        "gross_collected_ngwee": int(parts[0]),
        "commission_captured_ngwee": int(parts[1]),
        "vendor_released_ngwee": int(parts[2]),
        "delivery_fee_captured_ngwee": int(parts[3]),
        # Escrow refilled by event_advance_recovery (cancelled event after an advance).
        "advance_recovered_ngwee": int(parts[4]),
    }
