"""Commission engine — bps from purchase-time snapshot, integer floor.

No stacking: a line pays exactly the snapshot ``rate_bps`` (wholesale lines are snapshotted
at the published ``supplies`` rate at checkout, see ``orders.create``)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from app.services.ledger.engine import post_transaction
from app.services.ledger.templates import LedgerTemplate, commission_ngwee_from_bps

FREE_EVENTS_CATEGORY = "free_events"


class FreeOrderCommissionError(ValueError):
    """Raised when commission is attempted on a free (zero-price) order."""


def snapshot_is_free(snapshot: Mapping[str, Any]) -> bool:
    """True only for a genuinely free order (the RSVP / free-booking paths set is_free).

    The zero-commission ``free_events`` category is NOT free: its paid tickets
    still carry money and must post ledger legs (mirrors private.order_is_free).
    """
    return snapshot.get("is_free") is True


@dataclass(frozen=True, slots=True)
class CommissionLineResult:
    listing_id: str | None
    category_key: str
    line_total_ngwee: int
    base_rate_bps: int
    effective_rate_bps: int
    commission_ngwee: int
    wholesale: bool


@dataclass(frozen=True, slots=True)
class OrderCommissionResult:
    lines: tuple[CommissionLineResult, ...]
    gross_ngwee: int
    commission_ngwee: int


@dataclass(frozen=True, slots=True)
class CommissionCaptureResult:
    order_id: str
    commission: OrderCommissionResult
    posted_transaction_ids: tuple[str, ...]


def commission_ngwee_for_line(*, line_total_ngwee: int, rate_bps: int) -> int:
    """Integer-exact bps → ngwee using floor division (matches ledger template)."""
    if rate_bps <= 0 or line_total_ngwee <= 0:
        return 0
    return commission_ngwee_from_bps(gross_ngwee=line_total_ngwee, commission_bps=rate_bps)


def effective_rate_bps(*, base_rate_bps: int, category_key: str, wholesale: bool) -> int:
    """Resolve the purchase-time rate: the snapshot rate, never stacked.

    ``wholesale`` is accepted for snapshot compatibility only. It never changes the rate: a
    wholesale (supplies) line already carries the published supplies rate in ``base_rate_bps``.
    """
    del wholesale
    if category_key == FREE_EVENTS_CATEGORY or base_rate_bps <= 0:
        return 0
    return base_rate_bps


def parse_snapshot_lines(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalize ``orders.commission_snapshot`` into per-line dicts."""
    raw_lines = snapshot.get("lines")
    if isinstance(raw_lines, list) and raw_lines:
        return [line for line in raw_lines if isinstance(line, dict)]
    fallback_rate = snapshot.get("rate_bps")
    if isinstance(fallback_rate, int):
        return [
            {
                "listing_id": None,
                "category_key": str(snapshot.get("category_key", "default")),
                "rate_bps": fallback_rate,
                "line_total_ngwee": int(snapshot.get("line_total_ngwee", 0)),
                "wholesale": bool(snapshot.get("wholesale", False)),
            }
        ]
    return []


def compute_order_commission(snapshot: Mapping[str, Any]) -> OrderCommissionResult:
    """Compute total commission from the immutable purchase-time snapshot."""
    line_results: list[CommissionLineResult] = []
    gross = 0
    total_commission = 0

    for line in parse_snapshot_lines(snapshot):
        line_total = int(line.get("line_total_ngwee", 0))
        category_key = str(line.get("category_key", "default"))
        base_rate = int(line.get("rate_bps", 0))
        wholesale = bool(line.get("wholesale", False))
        rate = effective_rate_bps(
            base_rate_bps=base_rate,
            category_key=category_key,
            wholesale=wholesale,
        )
        commission = commission_ngwee_for_line(line_total_ngwee=line_total, rate_bps=rate)
        gross += line_total
        total_commission += commission
        line_results.append(
            CommissionLineResult(
                listing_id=(
                    str(line["listing_id"]) if line.get("listing_id") is not None else None
                ),
                category_key=category_key,
                line_total_ngwee=line_total,
                base_rate_bps=base_rate,
                effective_rate_bps=rate,
                commission_ngwee=commission,
                wholesale=wholesale,
            )
        )

    return OrderCommissionResult(
        lines=tuple(line_results),
        gross_ngwee=gross,
        commission_ngwee=total_commission,
    )


def commission_for_refunded_item(
    snapshot: Mapping[str, Any], *, item_ngwee: int, listing_id: str | None = None
) -> int:
    """Commission Convergeo captured on a refunded item (same floor maths as the capture).

    Uses the snapshot line of the item's listing; when that is unknown or ambiguous, the
    order's blended rate. Never more than the item price, never negative.
    """
    item = max(0, item_ngwee)
    result = compute_order_commission(snapshot)
    lines = [ln for ln in result.lines if ln.line_total_ngwee > 0]
    matching = [ln for ln in lines if listing_id is not None and ln.listing_id == listing_id]
    if matching:
        rates = {ln.effective_rate_bps for ln in matching}
        if len(rates) == 1:
            return min(item, commission_ngwee_for_line(line_total_ngwee=item, rate_bps=rates.pop()))
    if not lines or result.gross_ngwee <= 0:
        return 0
    rates = {ln.effective_rate_bps for ln in lines}
    if len(rates) == 1:
        return min(item, commission_ngwee_for_line(line_total_ngwee=item, rate_bps=rates.pop()))
    return min(item, (result.commission_ngwee * item) // result.gross_ngwee)


def capture_order_commission(
    *,
    order_id: str,
    commission_snapshot: Mapping[str, Any],
    idempotency_key_prefix: str,
    payment_id: str | None = None,
) -> CommissionCaptureResult:
    """Compute snapshot commission and post per-line ``commission_capture`` ledger entries.

    Free orders never reach the ledger: attempting it is a bug, so it fails loudly
    (the DB trigger ``ledger_transactions_reject_free_order`` backs this up).
    """
    if snapshot_is_free(commission_snapshot):
        raise FreeOrderCommissionError(f"order {order_id} is free; no commission allowed")
    commission = compute_order_commission(commission_snapshot)
    posted_ids: list[str] = []

    seen_suffixes: set[str] = set()
    for index, line in enumerate(commission.lines):
        if line.commission_ngwee <= 0:
            continue
        # One key per snapshot line. The first line of a listing keeps the
        # historic ``-commission-{listing_id}`` key (retries of already captured
        # orders stay idempotent); later lines of the same listing (split bundle
        # lines, variants) get the line index so they are not skipped (#1220).
        suffix = line.listing_id or str(index)
        if suffix in seen_suffixes:
            suffix = f"{suffix}-{index}"
        seen_suffixes.add(suffix)
        posted = post_transaction(
            idempotency_key=f"{idempotency_key_prefix}-commission-{suffix}",
            template=LedgerTemplate.COMMISSION_CAPTURE,
            order_id=order_id,
            payment_id=payment_id,
            gross_ngwee=line.line_total_ngwee,
            commission_bps=line.effective_rate_bps,
        )
        posted_ids.append(posted.id)

    return CommissionCaptureResult(
        order_id=order_id,
        commission=commission,
        posted_transaction_ids=tuple(posted_ids),
    )
