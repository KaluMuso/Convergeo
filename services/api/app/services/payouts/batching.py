"""Batch payout processing for vendors with released balance."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, cast

from app.services.db import run_sql_script
from app.services.ledger.engine import LedgerError
from app.services.payouts.eligibility import compute_eligibility
from app.services.payouts.execution import (
    BankPayoutFn,
    MomoPayoutFn,
    PayoutExecutionResult,
    PayoutOutcome,
    execute_vendor_payout,
)
from app.services.payouts.policy import load_payout_policy
from app.services.payouts.resolve_check import ResolveAccountFn, ResolveBankAccountFn


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


@dataclass(slots=True)
class BatchStats:
    vendors_scanned: int
    payouts_attempted: int
    paid: int
    processing: int
    held: int
    deferred: int
    failed: int
    skipped: int
    # Vendors at/over the threshold that were NOT paid because auto-payouts are off
    # (each needs an explicit approved /execute call). Defaults keep old callers valid.
    awaiting_approval: int = 0
    threshold_ngwee: int = 0


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [cast(dict[str, Any], row) for row in data if isinstance(row, dict)]
    return []


def list_vendors_with_released_balance(
    service_client: ServiceRoleClient,
    *,
    min_ngwee: int = 1,
    limit: int = 100,
) -> list[str]:
    """Return vendor IDs with positive released balance (ledger-derived).

    Candidates come from ONE ledger query (active vendors whose ``vendor_payable``
    account is in credit by at least ``min_ngwee``, largest balance first), so a
    vendor is never skipped because of its position in the vendors table (qa-1 #1226).
    Eligibility (holds, caps, reservations) is still computed per candidate.
    """
    script = f"""
SELECT v.id::text
FROM public.vendors v
JOIN public.ledger_accounts la
  ON la.vendor_id = v.id AND la.kind = 'vendor_payable'
JOIN public.ledger_postings lp ON lp.account_id = la.id
WHERE v.status = 'active'
GROUP BY v.id
HAVING -sum(lp.amount_ngwee) >= {int(min_ngwee)}
ORDER BY -sum(lp.amount_ngwee) DESC, v.id
LIMIT {int(limit)};
"""
    result = run_sql_script(script)
    if not result.ok:
        raise LedgerError(f"payable vendor lookup failed: {result.error}")
    vendor_ids: list[str] = []
    for raw in result.rows:
        vendor_id = str(raw).strip()
        if not vendor_id:
            continue
        eligibility = compute_eligibility(service_client, vendor_id)
        if eligibility.available_ngwee >= min_ngwee:
            vendor_ids.append(vendor_id)
    return vendor_ids


async def run_payout_batch(
    service_client: ServiceRoleClient,
    *,
    vendor_ids: list[str] | None = None,
    resolve_account: ResolveAccountFn,
    resolve_bank_account: ResolveBankAccountFn | None = None,
    initiate_momo_payout: MomoPayoutFn,
    initiate_bank_payout: BankPayoutFn,
    min_ngwee: int = 1,
    limit: int = 50,
) -> tuple[BatchStats, list[PayoutExecutionResult]]:
    # King policy (7 Dec): batch/auto-queue only pays balances >= the platform_config
    # threshold (K150), never below; explicit vendor_ids (manual) keep min_ngwee.
    policy = load_payout_policy(service_client.client)
    if vendor_ids is None:
        min_ngwee = max(min_ngwee, policy.threshold_ngwee)
    targets = vendor_ids or list_vendors_with_released_balance(
        service_client,
        min_ngwee=min_ngwee,
        limit=limit,
    )

    stats = BatchStats(
        vendors_scanned=len(targets),
        payouts_attempted=0,
        paid=0,
        processing=0,
        held=0,
        deferred=0,
        failed=0,
        skipped=0,
        threshold_ngwee=policy.threshold_ngwee,
    )
    results: list[PayoutExecutionResult] = []

    if vendor_ids is None and not policy.auto_enabled:
        # Auto-payouts are off: report who is due, send nothing.
        stats.awaiting_approval = len(targets[:limit])
        return stats, results

    for vendor_id in targets[:limit]:
        eligibility = compute_eligibility(service_client, vendor_id)
        if eligibility.available_ngwee < min_ngwee:
            stats.skipped += 1
            continue

        stats.payouts_attempted += 1
        try:
            result = await execute_vendor_payout(
                service_client,
                vendor_id=vendor_id,
                amount_ngwee=None,
                resolve_account=resolve_account,
                resolve_bank_account=resolve_bank_account,
                initiate_momo_payout=initiate_momo_payout,
                initiate_bank_payout=initiate_bank_payout,
            )
        except Exception:
            stats.failed += 1
            continue

        results.append(result)
        if result.outcome == PayoutOutcome.PAID:
            stats.paid += 1
        elif result.outcome == PayoutOutcome.PROCESSING:
            stats.processing += 1
        elif result.outcome == PayoutOutcome.HELD:
            stats.held += 1
        elif result.outcome == PayoutOutcome.DEFERRED:
            stats.deferred += 1
        else:
            stats.failed += 1

    return stats, results
