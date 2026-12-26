"""Internal batch jobs for order auto-confirm and auto-release (M09-P10)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.internal_token import (
    InternalTokenMisconfigured,
    resolve_internal_token,
    tokens_match,
)
from app.errors import AppError
from app.schemas.base import StrictModel
from app.services.db import SqlResult
from app.services.escrow.release import (
    DEFAULT_RELEASE_AFTER_DELIVERED_HOURS,
    DEFAULT_RELEASE_AFTER_SHIPPED_DAYS,
    OPEN_DISPUTE_STATUSES,
    ReleaseResult,
    evaluate_and_release,
)
from app.services.notifications.unpaid import notify_unpaid_expired, notify_unpaid_reminder
from app.services.orders.audit import run_sql_script, sql_literal
from app.services.orders.state import (
    IN_FLIGHT_ATTEMPT_MAX_AGE_MINUTES,
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    OrderTransitionError,
    transition_order,
)
from app.services.orders.unpaid_window import (
    DEFAULT_WINDOW_MINUTES,
    PAY_LATER_FLAG,
    REMINDER_LEAD_MINUTES,
    WINDOW_KEY,
    parse_window_minutes,
)
from app.services.payments.cod import collection_idempotency_key
from app.services.payments.unanswered import (
    JOB_MIN_AGE_SECONDS,
    UnansweredOutcome,
    cancel_unanswered_attempt,
)
from fastapi import APIRouter, Depends, Request
from pydantic import Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/order-jobs", tags=["internal-order-jobs"])

_INTERNAL_TOKEN_ENV = "INTERNAL_ORDER_JOBS_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-order-jobs"

UNPAID_CANCEL_HOURS_KEY = "unpaid_order_cancel_hours"
DEFAULT_UNPAID_CANCEL_HOURS = 12
UNPAID_CANCEL_NOTE = "Auto-cancelled: prepaid order unpaid after {window}"

VENDOR_ACCEPT_HOURS_KEY = "vendor_accept_hours"
DEFAULT_VENDOR_ACCEPT_HOURS = 24
# A mistaken config (e.g. 1) must not cancel paid orders after an hour.
MIN_VENDOR_ACCEPT_HOURS = 12
# Only orders paid at/after this instant are ever auto-cancelled, so switching the flag
# on never mass-cancels the backlog. Missing or unparseable = the job stays off.
VENDOR_ACCEPT_SINCE_KEY = "vendor_accept_deadline_since"
VENDOR_ACCEPT_FLAG = "vendor_accept_deadline"
VENDOR_ACCEPT_NOTE = "Auto-cancelled: vendor did not accept this paid order within {hours}h"

DEFAULT_BATCH_LIMIT = 50
MAX_BATCH_LIMIT = 200


class BatchJobRequest(StrictModel):
    limit: int = Field(default=DEFAULT_BATCH_LIMIT, ge=1, le=MAX_BATCH_LIMIT)
    cursor: str | None = None


class AutoConfirmJobResponse(StrictModel):
    scanned: int
    processed: int
    skipped: int
    confirmed: int
    next_cursor: str | None = None


class UnpaidCancelJobResponse(StrictModel):
    scanned: int
    processed: int
    skipped: int
    cancelled: int
    next_cursor: str | None = None


class VendorAcceptDeadlineJobResponse(StrictModel):
    enabled: bool
    scanned: int
    cancelled: int
    refund_started: int
    skipped: int
    next_cursor: str | None = None


class LateCollectionRefundJobResponse(StrictModel):
    enabled: bool
    payouts_enabled: bool
    scanned: int
    refunded: int
    already_refunded: int
    manual_review: int
    failed: int


class AutoReleaseJobResponse(StrictModel):
    scanned: int
    processed: int
    skipped: int
    released: int
    held: int
    already_released: int
    not_eligible: int
    next_cursor: str | None = None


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


async def require_internal_order_jobs_token(request: Request) -> None:
    """Guard cron ticks — not publicly callable without the shared internal token."""
    expected = _expected_internal_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal order jobs token",
            http_status=401,
        )


def _sql_rows_or_fail(result: SqlResult, *, context: str) -> list[str]:
    if not result.ok:
        raise AppError(
            code="database_unavailable",
            message=f"Order job database query failed ({context})",
            http_status=503,
        )
    return result.rows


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


def _open_dispute_filter_sql() -> str:
    statuses_sql = ", ".join(sql_literal(status) for status in sorted(OPEN_DISPUTE_STATUSES))
    return f"""
NOT EXISTS (
  SELECT 1
  FROM public.disputes d
  WHERE d.order_id = o.id
    AND d.status IN ({statuses_sql})
)
"""


def _cursor_filter_sql(cursor: str | None) -> str:
    if not cursor:
        return ""
    cursor_sql = sql_literal(cursor)
    return f"AND o.id > {cursor_sql}::uuid"


def _list_auto_confirm_candidates(
    *,
    limit: int,
    cursor: str | None,
    now: datetime,
) -> list[str]:
    confirm_hours = _read_config_int(
        "release_after_delivered_hours",
        DEFAULT_RELEASE_AFTER_DELIVERED_HOURS,
    )
    deadline = now - timedelta(hours=confirm_hours)
    deadline_sql = sql_literal(deadline.isoformat())
    dispute_filter = _open_dispute_filter_sql()
    cursor_filter = _cursor_filter_sql(cursor)
    collect_key_prefix = sql_literal(collection_idempotency_key(""))
    # A delivered COD order stays `delivered` until its cash is booked:
    # confirm_cod_collection posts the collection and completes the order itself.
    # Auto-completing it first would hide uncollected cash behind `completed`.
    script = f"""
SELECT o.id::text
FROM public.orders o
INNER JOIN LATERAL (
  SELECT e.created_at
  FROM public.order_events e
  WHERE e.order_id = o.id
    AND e.to_status = 'delivered'
  ORDER BY e.created_at ASC
  LIMIT 1
) delivered ON true
WHERE o.status = 'delivered'
  AND delivered.created_at <= {deadline_sql}::timestamptz
  AND {dispute_filter}
  AND (
    o.cod = false
    OR EXISTS (
      SELECT 1
      FROM public.ledger_transactions lt
      WHERE lt.idempotency_key = ({collect_key_prefix} || o.id::text)
    )
  )
  {cursor_filter}
ORDER BY o.id ASC
LIMIT {int(limit)};
"""
    result = run_sql_script(script)
    return _sql_rows_or_fail(result, context="list_auto_confirm_candidates")


def _list_auto_release_candidates(
    *,
    limit: int,
    cursor: str | None,
    now: datetime,
) -> list[str]:
    release_days = _read_config_int(
        "release_after_shipped_days",
        DEFAULT_RELEASE_AFTER_SHIPPED_DAYS,
    )
    deadline = now - timedelta(days=release_days)
    deadline_sql = sql_literal(deadline.isoformat())
    dispute_filter = _open_dispute_filter_sql()
    cursor_filter = _cursor_filter_sql(cursor)
    release_key_prefix = sql_literal("release-")
    script = f"""
SELECT o.id::text
FROM public.orders o
INNER JOIN LATERAL (
  SELECT e.created_at
  FROM public.order_events e
  WHERE e.order_id = o.id
    AND e.to_status = 'shipped'
  ORDER BY e.created_at ASC
  LIMIT 1
) shipped ON true
WHERE o.status = 'shipped'
  AND shipped.created_at <= {deadline_sql}::timestamptz
  AND {dispute_filter}
  AND NOT EXISTS (
    SELECT 1
    FROM public.ledger_transactions lt
    WHERE lt.idempotency_key = ({release_key_prefix} || o.id::text)
  )
  -- Never release on the shipped timer when the latest courier dispatch ended
  -- without delivery (evaluate_and_release holds these too).
  AND coalesce((
    SELECT dr.status
    FROM public.dispatch_requests dr
    WHERE dr.order_id = o.id
    ORDER BY dr.created_at DESC, dr.id DESC
    LIMIT 1
  ), '') NOT IN ('failed', 'cancelled')
  {cursor_filter}
ORDER BY o.id ASC
LIMIT {int(limit)};
"""
    result = run_sql_script(script)
    return _sql_rows_or_fail(result, context="list_auto_release_candidates")


def _pay_later_on() -> bool:
    """Fail closed: a missing flag row or a failed read means pay-later is off."""
    result = run_sql_script(
        "SELECT enabled::text FROM public.feature_flags "
        f"WHERE flag = {sql_literal(PAY_LATER_FLAG)} LIMIT 1;"
    )
    return bool(result.ok and result.rows and result.rows[0] in {"t", "true"})


def _unpaid_window_minutes(*, pay_later: bool) -> int:
    """Pay-later: ``unpaid_order_window_minutes`` (default 120, bounded). Off: the hours timer."""
    if pay_later:
        return parse_window_minutes(_read_config_int(WINDOW_KEY, DEFAULT_WINDOW_MINUTES))
    hours = _read_config_int(UNPAID_CANCEL_HOURS_KEY, DEFAULT_UNPAID_CANCEL_HOURS)
    return (hours if hours >= 1 else DEFAULT_UNPAID_CANCEL_HOURS) * 60


def _list_unpaid_prepaid_candidates(
    *,
    limit: int,
    cursor: str | None,
    now: datetime,
    minutes: int,
) -> list[str]:
    """Placed PREPAID orders older than ``minutes`` with no money and no live attempt.

    An order is skipped (and re-checked on the next run) when ANY payment in its
    checkout scope succeeded, is in flight (initiated/ussd_pushed/pay_offline), or failed without a
    terminal provider verdict (webhook may still resolve it). Expired, cancelled and
    terminally failed attempts do not block the cancel.
    """
    deadline_sql = sql_literal((now - timedelta(minutes=minutes)).isoformat())
    cursor_filter = _cursor_filter_sql(cursor)
    script = f"""
SELECT o.id::text
FROM public.orders o
WHERE o.status = 'placed'
  AND o.cod = false
  AND o.created_at <= {deadline_sql}::timestamptz
  AND NOT public.order_has_collected_money(o.id)
  AND NOT EXISTS (
    SELECT 1
    FROM public.order_payment_checkouts(o.id) scope
    JOIN public.payments p ON p.checkout_group_id = scope.checkout_group_id
    WHERE p.status NOT IN ('expired', 'cancelled')
      AND NOT (p.status = 'failed'
               AND coalesce(p.raw->>'terminal_provider_failure', 'false') = 'true')
      AND p.created_at > now() - interval '{IN_FLIGHT_ATTEMPT_MAX_AGE_MINUTES} minutes'
  )
  {cursor_filter}
ORDER BY o.id ASC
LIMIT {int(limit)};
"""
    result = run_sql_script(script)
    return _sql_rows_or_fail(result, context="list_unpaid_prepaid_candidates")


def _process_unpaid_cancel(
    order_ids: list[str], minutes: int, *, pay_later: bool = False
) -> tuple[int, int]:
    """Cancel via the guarded transition (system actor, audit note). -> (cancelled, skipped).

    The guarded cancel releases stock and the coupon (its triggers) and refuses if money was
    collected or an attempt is live. With pay-later on, the customer
    gets the in-app "payment not received" notice instead of the generic "order cancelled" one.
    """
    cancelled = 0
    skipped = 0
    window = f"{minutes} min" if pay_later else f"{minutes // 60}h"
    for order_id in order_ids:
        try:
            transition_order(
                order_id=order_id,
                event=OrderEvent.CANCEL,
                actor_role=ActorRole.SYSTEM,
                actor_id=SYSTEM_ACTOR_ID,
                note=UNPAID_CANCEL_NOTE.format(window=window),
                notify=not pay_later,
            )
        except (OrderTransitionError, AppError):
            # Paid/attempted in the meantime or already moved: leave it, re-check next run.
            skipped += 1
            continue
        if pay_later:
            notify_unpaid_expired(order_id)
        cancelled += 1
    return cancelled, skipped


def _vendor_accept_hours() -> int:
    hours = _read_config_int(VENDOR_ACCEPT_HOURS_KEY, DEFAULT_VENDOR_ACCEPT_HOURS)
    return hours if hours >= MIN_VENDOR_ACCEPT_HOURS else DEFAULT_VENDOR_ACCEPT_HOURS


def _vendor_accept_since() -> datetime | None:
    result = run_sql_script(
        "SELECT value #>> '{}' FROM public.platform_config "
        f"WHERE key = {sql_literal(VENDOR_ACCEPT_SINCE_KEY)} LIMIT 1;"
    )
    if not result.ok or not result.rows:
        return None
    try:
        parsed = datetime.fromisoformat(result.rows[0].strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _list_unaccepted_paid_candidates(
    *,
    limit: int,
    cursor: str | None,
    now: datetime,
    hours: int,
    since: datetime,
) -> list[str]:
    """Placed PREPAID orders whose money arrived over ``hours`` ago and the vendor never acted on.

    The clock starts when the (latest) successful payment was recorded, not when the
    order was created, so a slow buyer never shortens the vendor's window.
    """
    deadline_sql = sql_literal((now - timedelta(hours=hours)).isoformat())
    since_sql = sql_literal(since.isoformat())
    cursor_filter = _cursor_filter_sql(cursor)
    script = f"""
SELECT o.id::text
FROM public.orders o
WHERE o.status = 'placed'
  AND o.cod = false
  AND public.order_has_collected_money(o.id)
  AND (
    SELECT max(p.updated_at)
    FROM public.order_payment_checkouts(o.id) scope
    JOIN public.payments p ON p.checkout_group_id = scope.checkout_group_id
    WHERE p.status = 'success'
  ) BETWEEN {since_sql}::timestamptz AND {deadline_sql}::timestamptz
  {cursor_filter}
ORDER BY o.id ASC
LIMIT {int(limit)};
"""
    result = run_sql_script(script)
    return _sql_rows_or_fail(result, context="list_unaccepted_paid_candidates")


def _process_vendor_accept_deadline(
    service_client: Any, order_ids: list[str], hours: int
) -> tuple[int, int, int]:
    """Refund destination first, then reject, then refund. -> (cancelled, refund_started, skipped).

    The destination is checked BEFORE the order is cancelled: a cancelled order is never
    ``placed`` again, so a refund that could not start afterwards would strand the money
    with nothing to retry it. An order with no provable paying number is left as it is
    (``skipped``) for support, and is re-checked on the next run.
    """
    from app.routers.vendor_orders import _start_vendor_reject_refund
    from app.services.refunds.destination import resolve_operator_refund_destination

    cancelled = refund_started = skipped = 0
    for order_id in order_ids:
        try:
            resolve_operator_refund_destination(
                service_client, order_id=order_id, requested_momo=None
            )
            transition_order(
                order_id=order_id,
                event=OrderEvent.REJECT,
                actor_role=ActorRole.SYSTEM,
                actor_id=SYSTEM_ACTOR_ID,
                note=VENDOR_ACCEPT_NOTE.format(hours=hours),
                refund_path=True,
            )
        except Exception:
            # No verified number, auth outage, the vendor acted meanwhile, or any other
            # failure: leave this order, keep the rest of the batch going.
            logger.warning(
                "vendor accept deadline: order skipped",
                extra={"order_id": order_id},
                exc_info=True,
            )
            skipped += 1
            continue
        cancelled += 1
        if _start_vendor_reject_refund(
            service_client, order_id=order_id, alert="vendor_accept_refund_pending"
        ):
            refund_started += 1
    return cancelled, refund_started, skipped


def _process_auto_confirm(
    service_client: Any,
    order_ids: list[str],
) -> tuple[int, int, int]:
    confirmed = 0
    skipped = 0
    for order_id in order_ids:
        try:
            transition_order(
                order_id=order_id,
                event=OrderEvent.AUTO_CONFIRM,
                actor_role=ActorRole.SYSTEM,
                actor_id=SYSTEM_ACTOR_ID,
                note="Auto-confirmed after delivery window",
            )
        except OrderTransitionError:
            skipped += 1
            continue

        try:
            evaluate_and_release(service_client, order_id)
        except Exception:
            # The order is already completed; the age-gated escrow sweeper retries it. One bad
            # order must not abort the rest of the batch.
            logger.exception(
                "auto-confirm: release failed; sweeper will retry",
                extra={"order_id": order_id},
            )
        confirmed += 1
    return confirmed, skipped, len(order_ids)


def _process_auto_release(
    service_client: Any,
    order_ids: list[str],
) -> tuple[int, int, int, int, int]:
    released = 0
    held = 0
    already_released = 0
    not_eligible = 0
    skipped = 0

    for order_id in order_ids:
        result: ReleaseResult = evaluate_and_release(service_client, order_id)
        if result.outcome == "released":
            released += 1
        elif result.outcome == "held":
            held += 1
            skipped += 1
        elif result.outcome == "already_released":
            already_released += 1
            skipped += 1
        else:
            not_eligible += 1
            skipped += 1

    return released, held, already_released, not_eligible, skipped


def _next_cursor(order_ids: list[str], limit: int) -> str | None:
    if len(order_ids) < limit:
        return None
    return order_ids[-1] if order_ids else None


@router.post(
    "/auto-confirm",
    response_model=AutoConfirmJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def auto_confirm_batch(
    body: BatchJobRequest | None = None,
) -> AutoConfirmJobResponse:
    from app.deps import get_supabase_client

    service = next(get_supabase_client())
    request = body or BatchJobRequest()
    now = datetime.now(UTC)
    order_ids = _list_auto_confirm_candidates(
        limit=request.limit,
        cursor=request.cursor,
        now=now,
    )
    confirmed, skipped, scanned = _process_auto_confirm(service, order_ids)
    return AutoConfirmJobResponse(
        scanned=scanned,
        processed=confirmed,
        skipped=skipped,
        confirmed=confirmed,
        next_cursor=_next_cursor(order_ids, request.limit),
    )


@router.post(
    "/cancel-unpaid",
    response_model=UnpaidCancelJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def cancel_unpaid_batch(
    body: BatchJobRequest | None = None,
) -> UnpaidCancelJobResponse:
    request = body or BatchJobRequest()
    pay_later = _pay_later_on()
    minutes = _unpaid_window_minutes(pay_later=pay_later)
    order_ids = _list_unpaid_prepaid_candidates(
        limit=request.limit,
        cursor=request.cursor,
        now=datetime.now(UTC),
        minutes=minutes,
    )
    cancelled, skipped = _process_unpaid_cancel(order_ids, minutes, pay_later=pay_later)
    return UnpaidCancelJobResponse(
        scanned=len(order_ids),
        processed=cancelled,
        skipped=skipped,
        cancelled=cancelled,
        next_cursor=_next_cursor(order_ids, request.limit),
    )


def _list_unpaid_reminder_candidates(
    *, limit: int, cursor: str | None, now: datetime, minutes: int
) -> list[str]:
    """One placed PREPAID order per checkout still unpaid, inside the last-30-minutes band.

    Skips orders with money collected or a live attempt (the customer is already paying), and
    any checkout the "To pay" list does not offer: it is paid whole, and products only.
    The in-app notice is deduped per order, so re-running a tick never repeats it.
    """
    lead = min(REMINDER_LEAD_MINUTES, minutes - 1)
    remind_from = sql_literal((now - timedelta(minutes=minutes - lead)).isoformat())
    expires_at = sql_literal((now - timedelta(minutes=minutes)).isoformat())
    cursor_filter = _cursor_filter_sql(cursor)
    script = f"""
SELECT o.id::text
FROM public.orders o
WHERE o.status = 'placed'
  AND o.cod = false
  AND o.created_at <= {remind_from}::timestamptz
  AND o.created_at > {expires_at}::timestamptz
  AND NOT public.order_has_collected_money(o.id)
  AND NOT EXISTS (
    SELECT 1
    FROM public.order_payment_checkouts(o.id) scope
    JOIN public.payments p ON p.checkout_group_id = scope.checkout_group_id
    WHERE p.status IN ('initiated', 'ussd_pushed', 'pay_offline', 'success')
  )
  AND NOT EXISTS (
    SELECT 1
    FROM public.orders whole
    LEFT JOIN public.order_items oi ON oi.order_id = whole.id
    WHERE whole.checkout_group_id = o.checkout_group_id
      AND (whole.status <> 'placed' OR oi.item_kind IS DISTINCT FROM 'product')
  )
  {cursor_filter}
ORDER BY o.id ASC
LIMIT {int(limit)};
"""
    return _sql_rows_or_fail(run_sql_script(script), context="list_unpaid_reminders")


@router.post(
    "/remind-unpaid",
    response_model=UnpaidCancelJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def remind_unpaid_batch(
    body: BatchJobRequest | None = None,
) -> UnpaidCancelJobResponse:
    """In-app reminder about 30 minutes before an unpaid order is auto-cancelled.

    Does nothing while the ``pay_later`` flag is off.
    """
    if not _pay_later_on():
        return UnpaidCancelJobResponse(
            scanned=0, processed=0, skipped=0, cancelled=0, next_cursor=None
        )
    request = body or BatchJobRequest()
    order_ids = _list_unpaid_reminder_candidates(
        limit=request.limit,
        cursor=request.cursor,
        now=datetime.now(UTC),
        minutes=_unpaid_window_minutes(pay_later=True),
    )
    sent = sum(1 for order_id in order_ids if notify_unpaid_reminder(order_id))
    return UnpaidCancelJobResponse(
        scanned=len(order_ids),
        processed=sent,
        skipped=len(order_ids) - sent,
        cancelled=0,
        next_cursor=_next_cursor(order_ids, request.limit),
    )


def _list_unanswered_checkouts(*, limit: int, cursor: str | None, now: datetime) -> list[str]:
    """Checkout groups whose placed prepaid order has an attempt unanswered for 30+ minutes."""
    deadline_sql = sql_literal((now - timedelta(seconds=JOB_MIN_AGE_SECONDS)).isoformat())
    cursor_filter = f"AND o.checkout_group_id > {sql_literal(cursor)}::uuid" if cursor else ""
    script = f"""
SELECT g.id::text FROM (SELECT DISTINCT o.checkout_group_id AS id
FROM public.orders o
JOIN public.payments p ON p.checkout_group_id = o.checkout_group_id
WHERE o.status = 'placed'
  AND o.cod = false
  AND p.rail IN ('mtn', 'airtel')
  AND p.status IN ('initiated', 'ussd_pushed', 'pay_offline')
  AND p.created_at <= {deadline_sql}::timestamptz
  AND NOT public.order_has_collected_money(o.id)
  {cursor_filter}) g
ORDER BY g.id
LIMIT {int(limit)};
"""
    return _sql_rows_or_fail(run_sql_script(script), context="list_unanswered_checkouts")


@router.post(
    "/cancel-unanswered",
    response_model=UnpaidCancelJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def cancel_unanswered_batch(
    body: BatchJobRequest | None = None,
) -> UnpaidCancelJobResponse:
    """Cancel Mobile Money attempts unanswered for 30 min, only when Lenco confirms no money.

    Frees the stock and coupon an unanswered prompt would otherwise hold until the 12h
    unpaid-order timer. Lenco unreachable or collected means skipped (re-checked next run).
    """
    from app.deps import get_supabase_client
    from app.services.payments.registry import get

    request = body or BatchJobRequest()
    service = next(get_supabase_client())
    group_ids = _list_unanswered_checkouts(
        limit=request.limit, cursor=request.cursor, now=datetime.now(UTC)
    )
    query_status = get("lenco").query_status
    cancelled = 0
    skipped = 0
    for group_id in group_ids:
        try:
            outcome = await cancel_unanswered_attempt(
                service,
                checkout_group_id=group_id,
                actor_role=ActorRole.SYSTEM,
                actor_id=SYSTEM_ACTOR_ID,
                min_age_seconds=JOB_MIN_AGE_SECONDS,
                query_status=query_status,
            )
        except Exception:
            # One bad group must not stop the batch; it is re-checked on the next tick.
            logger.warning(
                "cancel_unanswered.group_failed", extra={"group": group_id}, exc_info=True
            )
            skipped += 1
            continue
        if outcome == UnansweredOutcome.CANCELLED:
            cancelled += 1
        else:
            skipped += 1
    return UnpaidCancelJobResponse(
        scanned=len(group_ids),
        processed=cancelled,
        skipped=skipped,
        cancelled=cancelled,
        next_cursor=_next_cursor(group_ids, request.limit),
    )


@router.post(
    "/expire-unaccepted",
    response_model=VendorAcceptDeadlineJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def expire_unaccepted_batch(
    body: BatchJobRequest | None = None,
) -> VendorAcceptDeadlineJobResponse:
    """Cancel and refund paid orders the vendor never accepted within the window.

    Off unless the ``vendor_accept_deadline`` feature flag is on AND payouts are
    enabled: the refund is a customer payout, so cancelling while payouts are off
    would strand the buyer's money. Window: ``platform_config.vendor_accept_hours``
    (default 24, minimum 12). Only orders paid at/after
    ``platform_config.vendor_accept_deadline_since`` are touched; without that row the
    job stays off.
    """
    from app.deps import get_supabase_client
    from app.services.coupons.store import flag_enabled
    from app.services.payouts.gate import payouts_enabled

    service: Any = next(get_supabase_client())
    request = body or BatchJobRequest()
    if not flag_enabled(service, VENDOR_ACCEPT_FLAG) or not payouts_enabled():
        return VendorAcceptDeadlineJobResponse(
            enabled=False, scanned=0, cancelled=0, refund_started=0, skipped=0
        )
    since = _vendor_accept_since()
    if since is None:
        logger.warning("vendor accept deadline is on but %s is not set", VENDOR_ACCEPT_SINCE_KEY)
        return VendorAcceptDeadlineJobResponse(
            enabled=False, scanned=0, cancelled=0, refund_started=0, skipped=0
        )
    hours = _vendor_accept_hours()
    order_ids = _list_unaccepted_paid_candidates(
        limit=request.limit,
        cursor=request.cursor,
        now=datetime.now(UTC),
        hours=hours,
        since=since,
    )
    cancelled, refund_started, skipped = _process_vendor_accept_deadline(service, order_ids, hours)
    return VendorAcceptDeadlineJobResponse(
        enabled=True,
        scanned=len(order_ids),
        cancelled=cancelled,
        refund_started=refund_started,
        skipped=skipped,
        next_cursor=_next_cursor(order_ids, request.limit),
    )


@router.post(
    "/refund-late-collections",
    response_model=LateCollectionRefundJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def refund_late_collections_batch(
    body: BatchJobRequest | None = None,
) -> LateCollectionRefundJobResponse:
    """Refund Mobile Money that arrived after its order/attempt was cancelled.

    Off unless LATE_COLLECTION_AUTO_REFUND_ENABLED and PAYOUTS_ENABLED are both set;
    every refund is keyed by its payment id so repeated ticks never double-refund.
    """
    from app.deps import get_supabase_client
    from app.services.refunds.late_collection import sweep_late_collection_refunds

    service: Any = next(get_supabase_client())
    request = body or BatchJobRequest()
    outcome = sweep_late_collection_refunds(service, limit=request.limit)
    return LateCollectionRefundJobResponse(
        enabled=outcome.enabled,
        payouts_enabled=outcome.payouts_enabled,
        scanned=outcome.scanned,
        refunded=outcome.refunded,
        already_refunded=outcome.already_refunded,
        manual_review=outcome.manual_review,
        failed=outcome.failed,
    )


@router.post(
    "/auto-release",
    response_model=AutoReleaseJobResponse,
    dependencies=[Depends(require_internal_order_jobs_token)],
)
async def auto_release_batch(
    body: BatchJobRequest | None = None,
) -> AutoReleaseJobResponse:
    from app.deps import get_supabase_client

    service = next(get_supabase_client())
    request = body or BatchJobRequest()
    now = datetime.now(UTC)
    order_ids = _list_auto_release_candidates(
        limit=request.limit,
        cursor=request.cursor,
        now=now,
    )
    released, held, already_released, not_eligible, skipped = _process_auto_release(
        service,
        order_ids,
    )
    return AutoReleaseJobResponse(
        scanned=len(order_ids),
        processed=released,
        skipped=skipped,
        released=released,
        held=held,
        already_released=already_released,
        not_eligible=not_eligible,
        next_cursor=_next_cursor(order_ids, request.limit),
    )
