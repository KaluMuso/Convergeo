"""Read-only report data for the n8n Slack reports (payout prep, daily ops digest).

Nothing here writes, enqueues or moves money. Both endpoints return counts and
amounts only: no phone numbers, no emails, no full payout numbers (last 4 digits at most).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from app.deps import get_supabase_client
from app.routers.internal_digest import build_digest
from app.routers.internal_n8n import (
    _rows,
    _table,
    require_internal_n8n_token,
)
from app.services.payments.reconcile import fetch_lenco_primary_account
from app.services.payouts.batching import list_vendors_with_released_balance
from app.services.payouts.eligibility import check_velocity_deferred, compute_eligibility
from app.services.payouts.gate import payouts_enabled
from app.services.payouts.policy import load_payout_policy
from fastapi import APIRouter, Depends

router = APIRouter(prefix="/internal/n8n/reports", tags=["internal-n8n-reports"])

_PAYOUT_PREP_LIMIT = 100


def _count(client: Any, table: str, **filters: Any) -> int:
    query = _table(client, table).select("id", count="exact")
    for column, value in filters.items():
        if column.endswith("__gte"):
            query = query.gte(column[: -len("__gte")], value)
        elif column.endswith("__in"):
            query = query.in_(column[: -len("__in")], value)
        else:
            query = query.eq(column, value)
    response = query.limit(0).execute()
    count = getattr(response, "count", None)
    return count if isinstance(count, int) else len(_rows(response))


def _last4(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[-4:]


def _refunds_pending(client: Any) -> dict[str, int]:
    rows = _rows(_table(client, "refunds").select("amount_ngwee, status").execute())
    pending = [r for r in rows if str(r.get("status")) == "pending"]
    total = sum(int(r.get("amount_ngwee", 0)) for r in pending)
    return {"count": len(pending), "amount_ngwee": total}


def build_payout_prep(
    client: Any,
    *,
    lenco_balance_ngwee: int | None = None,
    lenco_error: str | None = None,
) -> dict[str, Any]:
    """Who could be paid today and what blocks them. Read-only; executes nothing."""
    now = datetime.now(UTC)
    policy = load_payout_policy(client.client)
    threshold = policy.threshold_ngwee
    # Ask for one extra so a full page can be told apart from "exactly 100".
    vendor_ids = list_vendors_with_released_balance(client, limit=_PAYOUT_PREP_LIMIT + 1)
    truncated = len(vendor_ids) > _PAYOUT_PREP_LIMIT
    vendor_ids = vendor_ids[:_PAYOUT_PREP_LIMIT]
    vendors_by_id: dict[str, dict[str, Any]] = {}
    if vendor_ids:
        vendors_by_id = {
            str(row["id"]): row
            for row in _rows(
                _table(client, "vendors")
                .select("id, display_name, payout_msisdn, payout_rail, payout_hold_until")
                .in_("id", vendor_ids)
                .execute()
            )
        }
    rows: list[dict[str, Any]] = []
    total_ready = 0
    payable_total = 0
    for vendor_id in vendor_ids:
        vendor = vendors_by_id.get(vendor_id, {})
        snapshot = compute_eligibility(client, vendor_id)
        hold_raw = vendor.get("payout_hold_until")
        hold_until: datetime | None = None
        if isinstance(hold_raw, str) and hold_raw:
            try:
                hold_until = datetime.fromisoformat(hold_raw.replace("Z", "+00:00"))
            except ValueError:
                hold_until = None
        has_number = bool(str(vendor.get("payout_msisdn") or "").strip())
        if not has_number:
            state = "no_payout_number"
        elif hold_until is not None and hold_until > now:
            state = "number_hold_active"
        elif snapshot.available_ngwee <= 0:
            state = "nothing_available"
        elif check_velocity_deferred(
            client, vendor_id=vendor_id, amount_ngwee=snapshot.available_ngwee
        ):
            state = "velocity_deferred"
        else:
            state = "ready"
            total_ready += snapshot.available_ngwee
        payable = state == "ready" and snapshot.available_ngwee >= threshold
        if payable:
            payable_total += snapshot.available_ngwee
        rows.append(
            {
                "vendor_name": str(vendor.get("display_name") or ""),
                "available_ngwee": snapshot.available_ngwee,
                "reserved_ngwee": snapshot.reserved_ngwee,
                "payout_number_last4": _last4(vendor.get("payout_msisdn")),
                "payout_rail": str(vendor.get("payout_rail") or ""),
                "hold_until": hold_until.isoformat() if hold_until else None,
                "state": state,
                "payable": payable,
            }
        )
    shortfall_ngwee: int | None = None
    if lenco_balance_ngwee is not None and payable_total > lenco_balance_ngwee:
        shortfall_ngwee = payable_total - lenco_balance_ngwee
    return {
        "generated_at": now.isoformat(),
        "payouts_enabled": payouts_enabled(),
        "payout_threshold_ngwee": threshold,
        "vendors": rows,
        "truncated": truncated,
        "ready_count": sum(1 for r in rows if r["state"] == "ready"),
        "ready_total_ngwee": total_ready,
        "payable_count": sum(1 for r in rows if r["payable"]),
        "payable_total_ngwee": payable_total,
        "refunds_pending": _refunds_pending(client),
        "lenco_balance_ngwee": lenco_balance_ngwee,
        "lenco_error": lenco_error,
        "shortfall_ngwee": shortfall_ngwee,
        "pending_payouts": _count(client, "payouts", status="pending"),
        "processing_payouts": _count(client, "payouts", status="processing"),
        "failed_payouts_24h": _count(
            client,
            "payouts",
            status="failed",
            updated_at__gte=(now - timedelta(hours=24)).isoformat(),
        ),
    }


def build_ops_digest(client: Any) -> dict[str, Any]:
    """Founder digest plus 24h activity counts. Counts only, no personal data."""
    since = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
    base = build_digest(client).model_dump(mode="json")
    return {
        **base,
        "last_24h": {
            "orders_created": _count(client, "orders", created_at__gte=since),
            "orders_completed": _count(client, "orders", status="completed", updated_at__gte=since),
            "orders_cancelled": _count(client, "orders", status="cancelled", updated_at__gte=since),
            "new_profiles": _count(client, "profiles", created_at__gte=since),
            "new_vendors": _count(client, "vendors", created_at__gte=since),
            "failed_notifications": _count(
                client, "notification_outbox", status="failed", created_at__gte=since
            ),
        },
        "totals": {
            "active_vendors": _count(client, "vendors", status="active"),
            "active_listings": _count(client, "vendor_listings", status="active"),
            "pending_notifications": _count(client, "notification_outbox", status="pending"),
        },
    }


@router.get("/payout-prep", dependencies=[Depends(require_internal_n8n_token)])
async def payout_prep(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    lenco_balance: int | None = None
    lenco_error: str | None = None
    try:
        snapshot = await fetch_lenco_primary_account()
        lenco_balance = snapshot.available_balance_ngwee
    except Exception as exc:  # noqa: BLE001 — report must still return vendor rows
        lenco_error = exc.__class__.__name__
    return build_payout_prep(
        supabase,
        lenco_balance_ngwee=lenco_balance,
        lenco_error=lenco_error,
    )


@router.get("/ops-digest", dependencies=[Depends(require_internal_n8n_token)])
async def ops_digest(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return build_ops_digest(supabase)
