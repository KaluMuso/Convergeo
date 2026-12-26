"""Read-only report data for the n8n Slack reports (payout prep, daily ops digest).

Nothing here writes, enqueues or moves money. Both endpoints return counts and
amounts only: no phone numbers, no emails, no full payout numbers (last 4 digits at most).
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from app.deps import get_supabase_client
from app.routers.internal_digest import build_digest
from app.routers.internal_n8n import (
    _rows,
    _table,
    require_internal_n8n_token,
)
from app.services.payments.lenco.reconciliation import LencoReconciliationAdapter
from app.services.payouts.batching import list_vendors_with_released_balance
from app.services.payouts.eligibility import check_velocity_deferred, compute_eligibility
from app.services.payouts.gate import payouts_enabled
from app.services.payouts.transfer_messages import TRANSFER_EVENTS, transfer_messages_enabled
from fastapi import APIRouter, Depends

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/n8n/reports", tags=["internal-n8n-reports"])

_PAYOUT_PREP_LIMIT = 100


def _count(client: Any, table: str, **filters: Any) -> int:
    query = _table(client, table).select("id", count="exact")
    for column, value in filters.items():
        if column.endswith("__gte"):
            query = query.gte(column[: -len("__gte")], value)
        elif column.endswith("__lt"):
            query = query.lt(column[: -len("__lt")], value)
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


def build_payout_prep(client: Any) -> dict[str, Any]:
    """Who could be paid today and what blocks them. Read-only; executes nothing."""
    now = datetime.now(UTC)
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
        rows.append(
            {
                "vendor_name": str(vendor.get("display_name") or ""),
                "available_ngwee": snapshot.available_ngwee,
                "reserved_ngwee": snapshot.reserved_ngwee,
                "payout_number_last4": _last4(vendor.get("payout_msisdn")),
                "payout_rail": str(vendor.get("payout_rail") or ""),
                "hold_until": hold_until.isoformat() if hold_until else None,
                "state": state,
            }
        )
    return {
        "generated_at": now.isoformat(),
        "payouts_enabled": payouts_enabled(),
        "vendors": rows,
        "truncated": truncated,
        "ready_count": sum(1 for r in rows if r["state"] == "ready"),
        "ready_total_ngwee": total_ready,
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
            # Sends that may have been accepted by the provider before a worker crashed. Never
            # resent automatically; a person checks the provider log and resolves them.
            "delivery_unknown_notifications": _count(
                client,
                "notification_outbox",
                status="failed",
                **{"payload->>delivery_unknown": "true"},
            ),
        },
    }


@router.get("/payout-prep", dependencies=[Depends(require_internal_n8n_token)])
async def payout_prep(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return build_payout_prep(supabase)


@router.get("/ops-digest", dependencies=[Depends(require_internal_n8n_token)])
async def ops_digest(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return build_ops_digest(supabase)


async def _lenco_available_balance_ngwee() -> int | None:
    """Read-only Lenco account balance. None when unconfigured or unreadable; never raises."""
    account_id = os.environ.get("LENCO_ACCOUNT_ID", "").strip()
    if not account_id:
        return None
    adapter = LencoReconciliationAdapter(configured_account_id=account_id)
    try:
        return await adapter.fetch_available_balance_ngwee()
    except Exception:  # noqa: BLE001 - unset token, bad body, network: always "unreadable"
        # Fixed string only: never log the exception text (it can carry URLs or key names).
        logger.warning("ops_money_lenco_balance_unreadable")
        return None
    finally:
        await adapter.aclose()


_SUM_PAGE = 1000
_SUM_MAX_PAGES = 100


def _sum_amount(client: Any, table: str, **filters: Any) -> int:
    """Sum amount_ngwee over every matching row, page by page (never silently truncated)."""
    total = 0
    for page in range(_SUM_MAX_PAGES):
        query = _table(client, table).select("amount_ngwee")
        for column, value in filters.items():
            query = query.eq(column, value)
        rows = _rows(
            query.order("id").range(page * _SUM_PAGE, (page + 1) * _SUM_PAGE - 1).execute()
        )
        total += sum(int(r.get("amount_ngwee") or 0) for r in rows)
        if len(rows) < _SUM_PAGE:
            return total
    raise RuntimeError("payouts sum exceeds the page cap")


def build_ops_money(client: Any, *, lenco_balance_ngwee: int | None) -> dict[str, Any]:
    """Counts and totals for the money alerts. Read-only; no personal data, no references."""
    now = datetime.now(UTC)

    def iso(delta: timedelta) -> str:
        return (now - delta).isoformat()

    bad_signature = _table(client, "webhook_events").select("id", count="exact")
    bad_signature = (
        bad_signature.eq("provider", "lenco")
        .eq("signature_valid", False)
        .gte("created_at", iso(timedelta(minutes=15)))
        .limit(0)
        .execute()
    )
    unprocessed = (
        _table(client, "webhook_events")
        .select("id", count="exact")
        .eq("provider", "lenco")
        .is_("processed_at", "null")
        .gte("created_at", iso(timedelta(hours=24)))
        .lt("created_at", iso(timedelta(minutes=10)))
        .limit(0)
        .execute()
    )

    # Lenco's transfer messages may wait for its answer on purpose, and close themselves with
    # their own staff alert. They are not a customer payment that is stuck.
    waiting_transfers = (
        (
            _table(client, "webhook_events")
            .select("id", count="exact")
            .eq("provider", "lenco")
            .eq("signature_valid", True)
            .in_("raw->>event", list(TRANSFER_EVENTS))
            .is_("processed_at", "null")
            .gte("created_at", iso(timedelta(hours=24)))
            .lt("created_at", iso(timedelta(minutes=10)))
            .limit(0)
            .execute()
        )
        if transfer_messages_enabled()
        else None
    )

    def _n(response: Any) -> int:
        count = getattr(response, "count", None)
        return count if isinstance(count, int) else len(_rows(response))

    payouts_due_ngwee: int | None
    try:
        prep = build_payout_prep(client)
        payouts_due_ngwee = (
            int(prep["ready_total_ngwee"])
            + _sum_amount(client, "payouts", status="pending")
            + _sum_amount(client, "payouts", status="processing")
        )
    except Exception:  # noqa: BLE001 - a broken prep must not hide the other signals
        logger.warning("ops_money_payouts_due_unreadable")
        payouts_due_ngwee = None
    return {
        "generated_at": now.isoformat(),
        "lenco_webhook_bad_signature_15m": _n(bad_signature),
        "lenco_webhook_unprocessed_10m": max(
            0, _n(unprocessed) - (_n(waiting_transfers) if waiting_transfers else 0)
        ),
        "payments_stuck_30m": _count(
            client,
            "payments",
            status__in=["initiated", "pending"],
            updated_at__lt=iso(timedelta(minutes=30)),
            created_at__gte=iso(timedelta(hours=24)),
        ),
        "lenco_available_balance_ngwee": lenco_balance_ngwee,
        "payouts_due_ngwee": payouts_due_ngwee,
        "in_stock_listings": _count(client, "vendor_listings", status="active", stock_qty__gte=1),
    }


@router.get("/ops-money", dependencies=[Depends(require_internal_n8n_token)])
async def ops_money(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return build_ops_money(supabase, lenco_balance_ngwee=await _lenco_available_balance_ngwee())
