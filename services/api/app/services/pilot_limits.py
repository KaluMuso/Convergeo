"""Closed-pilot spending limits, enforced server-side.

Three optional ``platform_config`` knobs (integer ngwee). A missing row, a
non-integer value, or a value <= 0 means that limit is OFF, so nothing changes
until an operator sets a row (no migration needed):

* ``pilot_max_order_ngwee``           - max total of one checkout (K1,000 = 100000).
* ``pilot_max_daily_customer_ngwee``  - max total a single customer may place per
  Africa/Lusaka calendar day (K5,000 = 500000).
* ``pilot_max_daily_platform_ngwee``  - optional platform-wide cap per day.

The daily total counts checkouts that are ``completed`` or ``pending`` with at
least one non-cancelled order. Expired/abandoned checkouts (failed or timed-out
payments) and fully cancelled orders do not count. The checkout being evaluated
is excluded from "already spent" and added back as the new amount, so retries and
payment initiation for an already-ordered group are not double counted.

Enforced in ``create_orders_atomic`` (every rail, incl. COD) and
``claim_payment_attempt`` (every collection). Fails closed on a read error only
when a limit is configured; with no limits set it performs a single config read.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from app.errors import AppError

ORDER_KEY = "pilot_max_order_ngwee"
DAILY_CUSTOMER_KEY = "pilot_max_daily_customer_ngwee"
DAILY_PLATFORM_KEY = "pilot_max_daily_platform_ngwee"
_KEYS = (ORDER_KEY, DAILY_CUSTOMER_KEY, DAILY_PLATFORM_KEY)

LUSAKA = timezone(timedelta(hours=2), "Africa/Lusaka")  # CAT, no DST
_COUNTED_GROUP_STATUSES = ("pending", "completed")
_CACHE_TTL_SECONDS = 30.0
_cache: tuple[float, PilotLimits] | None = None
_lock = threading.Lock()
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PilotLimits:
    max_order_ngwee: int | None = None
    max_daily_customer_ngwee: int | None = None
    max_daily_platform_ngwee: int | None = None

    @property
    def any_set(self) -> bool:
        return any(
            v is not None
            for v in (
                self.max_order_ngwee,
                self.max_daily_customer_ngwee,
                self.max_daily_platform_ngwee,
            )
        )


def clear_pilot_limits_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def _limit_value(raw: Any, key: str = "") -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        logger.warning("pilot limit %s ignored: invalid value %r", key, raw)
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError:
            logger.warning("pilot limit %s ignored: invalid value %r", key, raw)
            return None
    else:
        logger.warning("pilot limit %s ignored: invalid value %r", key, raw)
        return None
    return value if value > 0 else None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def load_pilot_limits(client: Any) -> PilotLimits:
    global _cache
    now = datetime.now(UTC).timestamp()
    with _lock:
        if _cache is not None and _cache[0] > now:
            return _cache[1]
    response = (
        client.table("platform_config").select("key, value").in_("key", list(_KEYS)).execute()
    )
    by_key = {
        str(row.get("key")): _limit_value(row.get("value"), str(row.get("key")))
        for row in _rows(response)
    }
    limits = PilotLimits(
        max_order_ngwee=by_key.get(ORDER_KEY),
        max_daily_customer_ngwee=by_key.get(DAILY_CUSTOMER_KEY),
        max_daily_platform_ngwee=by_key.get(DAILY_PLATFORM_KEY),
    )
    with _lock:
        _cache = (now + _CACHE_TTL_SECONDS, limits)
    return limits


def lusaka_day_start_utc(now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(LUSAKA)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def _format_k(ngwee: int) -> str:
    whole, cents = divmod(ngwee, 100)
    return f"K{whole:,}" if cents == 0 else f"K{whole:,}.{cents:02d}"


def _spent_today_ngwee(
    client: Any, *, customer_id: str | None, exclude_group_id: str, since: datetime
) -> int:
    query = (
        client.table("checkout_groups")
        .select("id, total_ngwee")
        .in_("status", list(_COUNTED_GROUP_STATUSES))
        .gte("created_at", since.isoformat())
        .neq("id", exclude_group_id)
    )
    if customer_id is not None:
        query = query.eq("customer_id", customer_id)
    groups = _rows(query.execute())
    if not groups:
        return 0
    group_ids = [str(g["id"]) for g in groups]
    live = _rows(
        client.table("orders")
        .select("checkout_group_id")
        .in_("checkout_group_id", group_ids)
        .neq("status", "cancelled")
        .execute()
    )
    live_ids = {str(o["checkout_group_id"]) for o in live}
    return sum(int(g["total_ngwee"]) for g in groups if str(g["id"]) in live_ids)


def enforce_pilot_limits(
    client: Any,
    *,
    customer_id: str,
    checkout_group_id: str,
    total_ngwee: int,
    now: datetime | None = None,
) -> None:
    """Raise a 422 ``AppError`` if this checkout would exceed a configured limit."""
    limits = load_pilot_limits(client)
    if not limits.any_set:
        return
    cap = limits.max_order_ngwee
    if cap is not None and total_ngwee > cap:
        raise AppError(
            code="checkout.pilot_order_limit",
            message=(
                f"During our pilot, a single order can be at most {_format_k(cap)}. "
                "Please reduce your cart and try again."
            ),
            http_status=422,
            details={
                "message_key": "checkout.payment.pilotOrderLimit",
                "limit_ngwee": cap,
                "total_ngwee": total_ngwee,
            },
        )
    since = lusaka_day_start_utc(now)
    for scope, daily_cap, owner in (
        ("customer", limits.max_daily_customer_ngwee, customer_id),
        ("platform", limits.max_daily_platform_ngwee, None),
    ):
        if daily_cap is None:
            continue
        spent = _spent_today_ngwee(
            client, customer_id=owner, exclude_group_id=checkout_group_id, since=since
        )
        if spent + total_ngwee > daily_cap:
            if scope == "customer":
                message = (
                    f"During our pilot, you can place up to {_format_k(daily_cap)} of orders "
                    f"per day. You can order up to {_format_k(max(daily_cap - spent, 0))} more "
                    "today."
                )
                key = "checkout.payment.pilotDailyLimit"
            else:
                message = (
                    "We have reached our pilot's daily ordering limit. Please try again tomorrow."
                )
                key = "checkout.payment.pilotPlatformLimit"
            # Never expose the platform cap or today's platform volume to customers.
            details: dict[str, Any] = {"message_key": key}
            if scope == "customer":
                details["limit_ngwee"] = daily_cap
                details["remaining_ngwee"] = max(daily_cap - spent, 0)
            raise AppError(
                code=f"checkout.pilot_daily_limit_{scope}",
                message=message,
                http_status=422,
                details=details,
            )


_CLOSED_ORDER_STATUSES = ("delivered", "completed", "cancelled")
COD_OPEN_ORDER_MARKER = "FIXA_COD_OPEN_ORDER_LIMIT"
COD_OPEN_CAP_MARKER = "FIXA_COD_OPEN_CAP"
COD_STRIKES_MARKER = "FIXA_COD_STRIKES_BLOCKED"
COD_PHONE_REQUIRED_MARKER = "FIXA_COD_PHONE_REQUIRED"
COD_CHECK_UNAVAILABLE_MARKER = "FIXA_COD_CHECK_UNAVAILABLE"


def cod_open_order_error() -> AppError:
    return AppError(
        code="checkout.cod_open_order_limit",
        message=(
            "During our pilot you can have one cash on delivery order open at a time. "
            "Please wait until it is delivered, or pay with Mobile Money or card."
        ),
        http_status=422,
        details={"message_key": "checkout.payment.codOpenOrderLimit", "field": "method"},
    )


def cod_cash_error_for_marker(error: str) -> AppError | None:
    """Map a cash guard marker from the order transaction to a customer error (else None)."""
    if COD_STRIKES_MARKER in error:
        return AppError(
            code="checkout.cod_disabled_strikes",
            message=(
                "Cash on delivery is switched off for you because two cash orders were "
                "refused or missed. Please pay with Mobile Money or card."
            ),
            http_status=422,
            details={"message_key": "checkout.payment.codStrikesBlocked", "field": "method"},
        )
    if COD_OPEN_CAP_MARKER in error:
        return AppError(
            code="checkout.cod_open_cap",
            message=(
                "You have too much open cash on delivery value. Please wait until your open "
                "cash orders are delivered, or pay with Mobile Money or card."
            ),
            http_status=422,
            details={"message_key": "checkout.payment.codOpenCap", "field": "method"},
        )
    if COD_PHONE_REQUIRED_MARKER in error:
        return AppError(
            code="checkout.cod_phone_required",
            message="Add a phone number to your account to pay cash on delivery.",
            http_status=422,
            details={"message_key": "checkout.payment.codPhoneRequired", "field": "method"},
        )
    if COD_CHECK_UNAVAILABLE_MARKER in error:
        return AppError(
            code="checkout.cod_check_unavailable",
            message="We could not check your cash on delivery orders. Please try again.",
            http_status=503,
        )
    return None


def cod_open_order_guard_sql(customer_sql: str, session_sql: str) -> str:
    """In-transaction guard: serialise per customer, then re-check.

    The advisory lock closes the race where two tabs/devices both pass the
    pre-check. Always on for COD during the pilot (not behind a platform_config
    row). A stuck open order (e.g. ``shipped``) blocks COD for that account until
    an admin completes or cancels it.
    """
    closed = ", ".join(f"'{status}'" for status in _CLOSED_ORDER_STATUSES)
    return f"""
DO $codlimit$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('cod_open_order:' || {customer_sql}::text));
  IF EXISTS (
    SELECT 1 FROM public.orders
    WHERE customer_id = {customer_sql} AND cod
      AND checkout_group_id <> {session_sql}
      AND status NOT IN ({closed})
  ) THEN
    RAISE EXCEPTION '{COD_OPEN_ORDER_MARKER}';
  END IF;
  -- #1810: cumulative open-cash cap and the two-strike ban, across the account AND the
  -- phone (locks keyed on both, taken inside the function). Any error aborts the order.
  PERFORM public.assert_cod_cash_allowed({customer_sql}, {session_sql});
END
$codlimit$;
"""


def enforce_one_open_cod_order(client: Any, *, customer_id: str, checkout_group_id: str) -> None:
    """Pilot rule: one open cash on delivery order per account (fast pre-check).

    Open = not delivered, completed or cancelled. Orders of the checkout being
    evaluated are excluded so a retry is not blocked by itself. Fails closed: a
    read error propagates and malformed data raises. The race between concurrent
    checkouts is closed by ``cod_open_order_guard_sql`` inside the order transaction.
    """
    response = (
        client.table("orders")
        .select("id, checkout_group_id")
        .eq("customer_id", customer_id)
        .eq("cod", True)
        .neq("checkout_group_id", checkout_group_id)
        .not_.in_("status", list(_CLOSED_ORDER_STATUSES))
        .limit(1)
        .execute()
    )
    data = getattr(response, "data", None)
    if not isinstance(data, list):
        raise AppError(
            code="checkout.cod_check_unavailable",
            message="We could not check your cash on delivery orders. Please try again.",
            http_status=503,
        )
    if data:
        raise cod_open_order_error()
