"""Admin dashboard aggregates — cached 5 minutes, ledger-derived liabilities."""

from __future__ import annotations

import logging
import os
import threading
import time
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Protocol, cast

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import (
    DASHBOARD_FINANCE_PERMISSIONS,
    CurrentUser,
    get_current_user,
    load_admin_permissions,
)
from app.deps import SupabaseServiceClient, get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.ask.spend import (
    MICROS_PER_USD,
    current_month_total_usd_micros,
    is_killed,
    reset_kill_switch,
)
from app.services.ledger.engine import account_balance_ngwee, resolve_account_id
from app.services.ledger.templates import AccountRef
from app.services.orders.audit import run_sql_script
from app.services.payments.reconcile import has_real_discrepancies, split_issues
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DASHBOARD_CACHE_TTL_SECONDS = 300.0
DEFAULT_AI_MONTHLY_CAP_USD = 15

_cache_lock = threading.Lock()
_cache_payload: DashboardOut | None = None
_cache_expires_at: float = 0.0

dashboard_router = APIRouter(prefix="/dashboard", tags=["admin-dashboard"])


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class OrdersByStatusOut(BaseModel):
    placed: int = 0
    confirmed: int = 0
    processing: int = 0
    ready: int = 0
    shipped: int = 0
    delivered: int = 0
    completed: int = 0
    cancelled: int = 0


class PayoutLiabilitiesOut(BaseModel):
    escrow_held_ngwee: int
    released_unpaid_ngwee: int
    total_ngwee: int


class ReconciliationTileOut(BaseModel):
    status: str = Field(
        description="green for certified current evidence; red for discrepancies; otherwise unknown"
    )
    report_id: str | None = None
    report_date: date | None = None
    has_mismatch: bool = False
    provenance: str = "MISSING"
    evidence_state: str = "missing"
    expected_report_date: date | None = None
    provider_account_id: str | None = None
    currency: str | None = None
    version_number: int | None = None
    input_fingerprint: str | None = None
    source_version: str | None = None
    certifiable: bool = False
    discrepancies: dict[str, Any] = Field(default_factory=dict)
    # Real balance/movement findings are split from the standing provider-feed
    # caveats: only the former set ``has_mismatch`` and turn the tile red.
    caveat_notes: list[str] = Field(default_factory=list)
    unmatched_payments: list[dict[str, Any]] = Field(default_factory=list)
    provider_ledger_balance_ngwee: int | None = None
    provider_available_balance_ngwee: int | None = None


class CatalogCountsOut(BaseModel):
    vendors: int
    listings: int
    products: int


class AiUsageTileOut(BaseModel):
    data_available: bool
    flagged: bool
    killed: bool = False
    spend_usd: float | None = None
    cap_usd: int


class KillSwitchResetOut(BaseModel):
    reset: bool
    killed: bool


class FunnelSnapshotOut(BaseModel):
    checkout_started: int
    checkout_completed: int
    orders_placed: int
    orders_completed: int


class DashboardOut(BaseModel):
    gmv_ngwee: int
    orders_by_status: OrdersByStatusOut
    # D3 (2026-11 RBAC audit): escrow held, unpaid liabilities and the reconciliation
    # report are finance data. Callers without finance.read / finance.operate get null
    # here and `finance_visible = false`; the aggregate cache always holds them.
    payout_liabilities: PayoutLiabilitiesOut | None
    reconciliation: ReconciliationTileOut | None
    finance_visible: bool = True
    counts: CatalogCountsOut
    ai_usage: AiUsageTileOut
    funnel: FunnelSnapshotOut
    cached_at: datetime


def clear_dashboard_cache() -> None:
    global _cache_payload, _cache_expires_at
    with _cache_lock:
        _cache_payload = None
        _cache_expires_at = 0.0


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [cast(dict[str, Any], row) for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return cast(dict[str, Any], data)
    if isinstance(data, list) and data:
        first = data[0]
        if isinstance(first, dict):
            return cast(dict[str, Any], first)
    return None


def platform_escrow_held_ngwee() -> int:
    """Ledger-derived escrow still held platform-wide (M12-P08 seam)."""
    account_id = resolve_account_id(AccountRef("escrow"))
    balance = account_balance_ngwee(account_id)
    return max(0, -balance)


def platform_released_unpaid_ngwee() -> int:
    """Sum of vendor_payable credits not yet paid out (negative balances)."""
    script = """
SELECT coalesce(sum(greatest(0, -vendor_bal)), 0)::text
FROM (
  SELECT la.id, coalesce(sum(lp.amount_ngwee), 0) AS vendor_bal
  FROM public.ledger_accounts la
  LEFT JOIN public.ledger_postings lp ON lp.account_id = la.id
  WHERE la.kind = 'vendor_payable'
  GROUP BY la.id
) per_vendor;
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise AppError(
            code="ledger_query_failed",
            message="Failed to derive released-unpaid liabilities",
            http_status=500,
            details={"error": result.error},
        )
    return int(result.rows[0])


def compute_payout_liabilities() -> PayoutLiabilitiesOut:
    escrow_held = platform_escrow_held_ngwee()
    released_unpaid = platform_released_unpaid_ngwee()
    return PayoutLiabilitiesOut(
        escrow_held_ngwee=escrow_held,
        released_unpaid_ngwee=released_unpaid,
        total_ngwee=escrow_held + released_unpaid,
    )


def compute_gmv_ngwee() -> int:
    script = """
SELECT coalesce(sum(item_totals.item_total + o.delivery_fee_ngwee), 0)::text
FROM public.orders o
JOIN (
  SELECT order_id, coalesce(sum(qty * unit_price_ngwee), 0) AS item_total
  FROM public.order_items
  GROUP BY order_id
) item_totals ON item_totals.order_id = o.id
WHERE o.status <> 'cancelled';
"""
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise AppError(
            code="dashboard_query_failed",
            message="Failed to compute GMV",
            http_status=500,
            details={"error": result.error},
        )
    return int(result.rows[0])


def _count_table(service_client: ServiceRoleClient, table: str) -> int:
    response = service_client.client.table(table).select("id", count="exact").limit(0).execute()
    count = getattr(response, "count", None)
    if isinstance(count, int):
        return count
    return len(_rows(response))


_ORDER_STATUSES: tuple[str, ...] = (
    "placed",
    "confirmed",
    "processing",
    "ready",
    "shipped",
    "delivered",
    "completed",
    "cancelled",
)


def _sql_counts(script: str, *, what: str) -> list[int]:
    """Run a one-row ``count(*) FILTER (...)`` aggregate and return its integer columns.

    1B-02: dashboard counts are SQL aggregates, not PostgREST row selects — a PostgREST
    select is capped at ``max_rows`` (1,000 on Supabase) and silently under-reports.
    """
    result = run_sql_script(script)
    if not result.ok or not result.rows:
        raise AppError(
            code="dashboard_query_failed",
            message=f"Failed to compute {what}",
            http_status=500,
            details={"error": result.error},
        )
    return [int(part) for part in result.rows[0].split("|")]


def _orders_by_status(service_client: ServiceRoleClient | None = None) -> OrdersByStatusOut:
    del service_client  # kept for call-site compatibility; counts come from SQL
    filters = ",\n  ".join(
        f"count(*) FILTER (WHERE status = '{status}')" for status in _ORDER_STATUSES
    )
    script = f"SELECT concat_ws('|',\n  {filters}\n) FROM public.orders;"
    counts = _sql_counts(script, what="orders by status")
    return OrdersByStatusOut(**dict(zip(_ORDER_STATUSES, counts, strict=True)))


def _latest_reconciliation(service_client: ServiceRoleClient) -> ReconciliationTileOut:
    # Writer's daily default is the most recent completed UTC day. Read only
    # this configured account and supported currency, not a globally newest row.
    expected = datetime.now(UTC).date() - timedelta(days=1)
    account = os.environ.get("LENCO_ACCOUNT_ID", "").strip()
    if not account:
        return ReconciliationTileOut(
            status="unknown", evidence_state="account_unconfigured", expected_report_date=expected
        )
    try:
        row = _single_row(
            service_client.client.table("reconciliation_report_versions")
            .select("*")
            .eq("provider_account_id", account)
            .eq("currency", "ZMW")
            .lte("report_date", expected.isoformat())
            .order("report_date", desc=True)
            .order("version_number", desc=True)
            .limit(1)
            .maybe_single()
            .execute()
        )
        provenance = "VERSIONED_ACCOUNT_BOUND"
        if row is None:
            row = _single_row(
                service_client.client.table("reconciliation_reports")
                .select("id, report_date, summary, discrepancies")
                .lte("report_date", expected.isoformat())
                .order("report_date", desc=True)
                .limit(1)
                .maybe_single()
                .execute()
            )
            provenance = "LEGACY_UNVERSIONED_ACCOUNT_UNBOUND"
    except Exception:
        # Reconciliation is independently unavailable; keep other aggregates usable.
        # Do not expose provider/transport exception details in responses or logs.
        logger.warning("Reconciliation report query failed")
        return ReconciliationTileOut(
            status="unknown",
            evidence_state="error",
            expected_report_date=expected,
            provider_account_id=account,
            currency="ZMW",
        )
    if row is None:
        return ReconciliationTileOut(
            status="unknown",
            expected_report_date=expected,
            provider_account_id=account,
            currency="ZMW",
        )
    raw_date = row.get("report_date")
    try:
        observed = date.fromisoformat(raw_date) if isinstance(raw_date, str) else raw_date
    except ValueError:
        observed = None
    summary = row.get("summary")
    discrepancies = row.get("discrepancies")
    valid_payload = isinstance(summary, dict) and isinstance(discrepancies, dict)
    discrepancies = discrepancies if isinstance(discrepancies, dict) else {}
    try:
        mismatch = has_real_discrepancies(
            discrepancies, summary if isinstance(summary, dict) else None
        )
        _, caveat_notes = split_issues(discrepancies)
        unmatched_payments = _unmatched_payment_rows(discrepancies)
    except (TypeError, ValueError):
        mismatch = False
        caveat_notes = []
        unmatched_payments = []
        valid_payload = False
    certifiable = isinstance(summary, dict) and summary.get("certifiable") is True
    if provenance.startswith("LEGACY"):
        state = "legacy_unbound"
    elif not valid_payload or not isinstance(observed, date):
        state = "invalid"
    elif observed != expected:
        state = "stale"
    elif mismatch:
        state = "unresolved"
    elif not certifiable:
        state = "noncertifying"
    else:
        state = "current_clean"
    return ReconciliationTileOut(
        status="red" if mismatch else "green" if state == "current_clean" else "unknown",
        report_id=str(row["id"]),
        report_date=observed,
        has_mismatch=mismatch,
        provenance=provenance,
        evidence_state=state,
        expected_report_date=expected,
        provider_account_id=row.get("provider_account_id"),
        currency=row.get("currency"),
        version_number=row.get("version_number"),
        input_fingerprint=row.get("input_fingerprint"),
        source_version=row.get("source_version"),
        certifiable=certifiable,
        discrepancies=discrepancies,
        caveat_notes=caveat_notes,
        unmatched_payments=unmatched_payments,
        provider_ledger_balance_ngwee=_int_or_none(
            summary.get("provider_ledger_balance_ngwee") if isinstance(summary, dict) else None
        ),
        provider_available_balance_ngwee=_int_or_none(
            summary.get("provider_available_balance_ngwee") if isinstance(summary, dict) else None
        ),
    )


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _unmatched_payment_rows(discrepancies: dict[str, Any]) -> list[dict[str, Any]]:
    """Unmatched provider/local movements as plain rows: side, amount, date."""
    rows: list[dict[str, Any]] = []
    for side, key in (("lenco", "provider_unmatched"), ("ledger", "local_unmatched")):
        entries = discrepancies.get(key)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rows.append(
                {
                    "side": side,
                    "amount_ngwee": _int_or_none(entry.get("amount_ngwee")),
                    "date": entry.get("date") if isinstance(entry.get("date"), str) else None,
                    "reference": str(entry.get("identity", "")),
                    "reason": str(entry.get("reason", "")),
                }
            )
    return rows


def _ai_monthly_cap_usd(service_client: ServiceRoleClient) -> int:
    response = (
        service_client.client.table("platform_config")
        .select("value")
        .eq("key", "ai_monthly_cap_usd")
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        return DEFAULT_AI_MONTHLY_CAP_USD
    value = row.get("value")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return DEFAULT_AI_MONTHLY_CAP_USD


def _funnel_snapshot(service_client: ServiceRoleClient | None = None) -> FunnelSnapshotOut:
    del service_client  # kept for call-site compatibility; counts come from SQL
    script = """
SELECT concat_ws('|',
  (SELECT count(*) FILTER (
     WHERE status IN ('pending', 'completed', 'abandoned', 'expired')
   ) FROM public.checkout_groups),
  (SELECT count(*) FILTER (WHERE status = 'completed') FROM public.checkout_groups),
  (SELECT count(*) FILTER (WHERE status <> 'cancelled') FROM public.orders),
  (SELECT count(*) FILTER (WHERE status = 'completed') FROM public.orders)
);
"""
    started, completed, placed, orders_completed = _sql_counts(script, what="funnel snapshot")
    return FunnelSnapshotOut(
        checkout_started=started,
        checkout_completed=completed,
        orders_placed=placed,
        orders_completed=orders_completed,
    )


def _build_ai_usage_tile(service_client: ServiceRoleClient) -> AiUsageTileOut:
    """Real Ask-spend tile from ``ask_spend_monthly`` + the kill-switch state.

    Aggregate money only — never per-user question content. Falls back to a
    'no data' placeholder if the spend row can't be read, so one flaky tile never
    breaks the whole dashboard.
    """
    cap_usd = _ai_monthly_cap_usd(service_client)
    client = service_client.client
    try:
        spent_micros = current_month_total_usd_micros(client=client)
        killed = is_killed(client=client)
    except Exception:  # noqa: BLE001 — a spend-read hiccup must not break the dashboard.
        logger.warning("AI-spend tile read failed; showing no-data placeholder", exc_info=True)
        return AiUsageTileOut(data_available=False, flagged=False, killed=False, cap_usd=cap_usd)
    return AiUsageTileOut(
        data_available=True,
        flagged=killed,
        killed=killed,
        spend_usd=round(spent_micros / MICROS_PER_USD, 2),
        cap_usd=cap_usd,
    )


def build_dashboard(service_client: ServiceRoleClient) -> DashboardOut:
    liabilities = compute_payout_liabilities()
    return DashboardOut(
        gmv_ngwee=compute_gmv_ngwee(),
        orders_by_status=_orders_by_status(service_client),
        payout_liabilities=liabilities,
        reconciliation=_latest_reconciliation(service_client),
        counts=CatalogCountsOut(
            vendors=_count_table(service_client, "vendors"),
            listings=_count_table(service_client, "vendor_listings"),
            products=_count_table(service_client, "products"),
        ),
        ai_usage=_build_ai_usage_tile(service_client),
        funnel=_funnel_snapshot(service_client),
        cached_at=datetime.now(UTC),
    )


def _get_cached_dashboard(service_client: ServiceRoleClient) -> DashboardOut:
    global _cache_payload, _cache_expires_at
    now = time.monotonic()
    with _cache_lock:
        cached = _cache_payload if now < _cache_expires_at else None
    if cached is not None:
        # Evidence can change during the aggregate TTL (append or UTC rollover).
        # Read outside the lock and leave the shared cached aggregate object intact.
        return cached.model_copy(update={"reconciliation": _latest_reconciliation(service_client)})

    payload = build_dashboard(service_client)
    with _cache_lock:
        _cache_payload = payload
        _cache_expires_at = now + DASHBOARD_CACHE_TTL_SECONDS
    return payload


def _without_finance(payload: DashboardOut) -> DashboardOut:
    return payload.model_copy(
        update={"payout_liabilities": None, "reconciliation": None, "finance_visible": False}
    )


def _cached_dashboard_without_finance(service_client: ServiceRoleClient) -> DashboardOut:
    """Serve the shared aggregate without the per-request reconciliation read."""
    global _cache_payload, _cache_expires_at
    now = time.monotonic()
    with _cache_lock:
        cached = _cache_payload if now < _cache_expires_at else None
    if cached is None:
        cached = build_dashboard(service_client)
        with _cache_lock:
            _cache_payload = cached
            _cache_expires_at = now + DASHBOARD_CACHE_TTL_SECONDS
    return _without_finance(cached)


@dashboard_router.get("", response_model=DashboardOut)
def get_admin_dashboard(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> DashboardOut:
    granted = load_admin_permissions(user, cast(SupabaseServiceClient, service_client))
    if DASHBOARD_FINANCE_PERMISSIONS & granted:
        return _get_cached_dashboard(service_client)
    return _cached_dashboard_without_finance(service_client)


admin_router.include_router(dashboard_router)


def _invalidate_dashboard_cache() -> None:
    """Drop the cached dashboard so the next read reflects a just-changed state."""
    global _cache_payload, _cache_expires_at
    with _cache_lock:
        _cache_payload = None
        _cache_expires_at = 0.0


# Defined directly on the admin router (prefix /admin, route_class=AdminAuditedRoute,
# require_role("admin")) so it audits + gates like /admin/echo and enumerates cleanly.
@admin_router.post("/ai-spend/reset-kill-switch", response_model=KillSwitchResetOut)
def reset_ai_kill_switch(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> KillSwitchResetOut:
    """Admin-only: clear the Ask $/mo kill-switch latch (audited).

    Aggregate control only — touches no per-user data. The clear is recorded to
    `audit_log` (who + when) and the dashboard cache is invalidated so the AI tile
    reflects the change immediately.
    """
    client = service_client.client
    reset = reset_kill_switch(client=client)
    killed = is_killed(client=client)
    recorder.record(
        action="ai.kill_switch.reset",
        entity_type="ask_spend_monthly",
        entity_id=None,
        before={"killed": True},
        after={"reset": reset, "killed": killed},
    )
    _invalidate_dashboard_cache()
    return KillSwitchResetOut(reset=reset, killed=killed)
