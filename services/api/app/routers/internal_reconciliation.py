from __future__ import annotations

import logging

from app.core.internal_token import (
    InternalTokenMisconfigured,
    resolve_internal_token,
    tokens_match,
)
from app.errors import AppError, get_request_id
from app.services.ledger.engine import LedgerAccountNotFoundError
from app.services.payments.lenco.reconciliation import LencoReconciliationError
from app.services.payments.reconcile import (
    DEFAULT_WEBHOOK_DRAIN_LIMIT,
    DailyReportResult,
    DrainResult,
    PollResult,
    attention_reasons,
    drain_pending_webhook_events,
    poll_non_terminal_payments,
    run_daily_reconciliation_report,
)
from app.services.payments.registry import get
from app.services.payouts.transfer_messages import (
    MESSAGE_SCAN_LIMIT,
    settle_transfer_messages,
    transfer_messages_enabled,
)
from fastapi import APIRouter, Depends, Request

router = APIRouter(prefix="/internal/reconciliation", tags=["internal-reconciliation"])
logger = logging.getLogger(__name__)

_INTERNAL_TOKEN_ENV = "INTERNAL_RECONCILIATION_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-reconciliation"


def _expected_internal_token() -> str:
    try:
        return resolve_internal_token(
            _INTERNAL_TOKEN_ENV,
            dev_default=_DEFAULT_INTERNAL_TOKEN,
        )
    except InternalTokenMisconfigured as exc:
        raise AppError(
            code="configuration_error",
            message=str(exc),
            http_status=503,
        ) from exc


async def require_internal_reconciliation_token(request: Request) -> None:
    """Guard cron ticks — not publicly callable without the shared internal token."""
    expected = _expected_internal_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal reconciliation token",
            http_status=401,
        )


@router.post(
    "/poll-tick",
    dependencies=[Depends(require_internal_reconciliation_token)],
)
async def reconciliation_poll_tick() -> dict[str, int]:
    """30-min poller: re-query non-terminal payments and close webhook gaps."""
    from app.deps import get_supabase_client

    service = next(get_supabase_client())
    strategy = get("lenco")
    stats: PollResult = await poll_non_terminal_payments(
        service,
        query_status=strategy.query_status,
    )
    return {
        "scanned": stats.scanned,
        "updated": stats.updated,
        "unchanged": stats.unchanged,
        "errors": stats.errors,
    }


@router.post(
    "/door-poll-tick",
    dependencies=[Depends(require_internal_reconciliation_token)],
)
async def door_payment_poll_tick() -> dict[str, int]:
    """Pay at the door: re-query open mobile-money prompts (webhook gap / lost network).

    Runs regardless of the ``pay_at_door`` flag: money already requested must
    still reach its outcome after the flag is switched off.
    """
    from app.services.payments import door as door_payments

    scanned = await door_payments.poll_open_attempts(get("lenco"))
    return {"scanned": scanned}


@router.post(
    "/webhook-drain-tick",
    dependencies=[Depends(require_internal_reconciliation_token)],
)
async def reconciliation_webhook_drain_tick() -> dict[str, int]:
    """Frequent tick: apply stored Lenco webhooks to the payment state machine.

    Fast path for the MoMo/USSD push confirmation — processes the webhook_events
    the ``/webhooks/lenco`` endpoint persisted, without a Lenco re-query.
    """
    from app.deps import get_supabase_client

    service = next(get_supabase_client())
    transfers_on = transfer_messages_enabled()
    # Waiting transfer messages stay in the queue, so read past them: they must never
    # hold up a customer's payment.
    limit = DEFAULT_WEBHOOK_DRAIN_LIMIT + (MESSAGE_SCAN_LIMIT if transfers_on else 0)
    stats: DrainResult = drain_pending_webhook_events(service, limit=limit)
    body = {
        "scanned": stats.scanned,
        "applied": stats.applied,
        "skipped": stats.skipped,
        "errors": stats.errors,
    }
    if transfers_on:
        # After the customer payments, and never able to undo them.
        try:
            transfers = await settle_transfer_messages(service)
        except Exception:
            logger.exception("transfer messages: tick failed")
            body["errors"] += 1
        else:
            body["payouts_settled"] = transfers.settled
            body["payouts_waiting"] = transfers.waiting
            body["payouts_need_a_person"] = transfers.needs_a_person
            body["errors"] += transfers.errors
    return body


@router.post(
    "/daily-report",
    dependencies=[Depends(require_internal_reconciliation_token)],
    responses={
        502: {
            "description": (
                "Lenco rejected or could not serve the reconciliation read (for example "
                "401 from a bad API key or a server IP not on Lenco's allow-list). No "
                "report is created."
            ),
        },
        503: {
            "description": (
                "A required ledger account is unavailable. Reconciliation fails without "
                "repairing the account or creating a report."
            ),
            "headers": {
                "X-Request-ID": {
                    "description": "Request correlation ID, also present in the error envelope",
                    "schema": {"type": "string"},
                }
            },
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["error"],
                        "properties": {
                            "error": {
                                "type": "object",
                                "required": ["code", "message", "details", "request_id"],
                                "properties": {
                                    "code": {"type": "string"},
                                    "message": {"type": "string"},
                                    "details": {"type": "object"},
                                    "request_id": {"type": "string"},
                                },
                            }
                        },
                    },
                    "example": {
                        "error": {
                            "code": "ledger_account_unavailable",
                            "message": "Ledger account required for reconciliation is unavailable",
                            "details": {},
                            "request_id": "00000000-0000-0000-0000-000000000001",
                        }
                    },
                }
            },
        },
    },
)
async def reconciliation_daily_report(request: Request) -> dict[str, object]:
    """Daily reconciliation: Lenco balance/transactions vs ledger (ngwee-exact)."""
    from app.deps import get_supabase_client

    service = next(get_supabase_client())
    try:
        result: DailyReportResult = await run_daily_reconciliation_report(service)
    except LedgerAccountNotFoundError as exc:
        logger.error(
            "reconciliation_daily_report_failed",
            extra={
                "request_id": get_request_id(request),
                "path": request.url.path,
                "failure_kind": "ledger_account_unavailable",
                "status_code": 503,
            },
        )
        raise AppError(
            code="ledger_account_unavailable",
            message="Ledger account required for reconciliation is unavailable",
            http_status=503,
        ) from exc
    except LencoReconciliationError as exc:
        upstream = exc.upstream_status
        auth_rejected = upstream in (401, 403)
        failure_kind = "lenco_auth_rejected" if auth_rejected else "lenco_unavailable"
        logger.error(
            "reconciliation_daily_report_failed",
            extra={
                "request_id": get_request_id(request),
                "path": request.url.path,
                "failure_kind": failure_kind,
                "upstream_status": upstream,
                "status_code": 502,
            },
        )
        raise AppError(
            code=failure_kind,
            message=(
                "Lenco rejected the API key or this server's IP address; "
                "check the live key and the Lenco IP allow-list"
                if auth_rejected
                else "Lenco could not be read for reconciliation"
            ),
            http_status=502,
            details={"upstream_status": upstream},
        ) from exc
    reasons = attention_reasons(result.summary, result.discrepancies)
    return {
        "needs_attention": bool(reasons),
        "attention_reasons": reasons,
        "report_id": result.report_id,
        "report_date": result.report_date.isoformat(),
        "created": result.created,
        "clean": result.clean,
        "summary": result.summary,
        "discrepancies": result.discrepancies,
    }
