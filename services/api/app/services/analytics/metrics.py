"""Convergeo Intelligence 1B-03: authoritative commercial metrics (plan §R-I).

Online payments and their orders come from ``orders``, ``order_items``,
``checkout_groups`` and ``payments`` through the SQL function
``public.analytics_commercial_daily(from, to)`` (the numbers the daily rollup stores).
Collected cash is added from ``ledger_transactions``. Nothing here
reads ``analytics_event_log`` or ``funnel_events`` snapshots.

Definitions (Africa/Lusaka reporting days, OD-9; timestamps stored in UTC):

* **orders placed** — orders created that day (any status).
* **orders paid** — orders whose checkout group has a payment with ``status='success'``
  (from the SQL function), plus cash on delivery orders whose cash is recorded as collected
  in the ledger (added here, see ``CASH_COLLECTED_SQL``). Orders count on the day they were
  created, so a cash order joins its day when the money is taken.
* **paid GMV** — ``sum(qty * unit_price_ngwee) + delivery_fee_ngwee`` over paid orders that
  are not cancelled. Integer ngwee throughout; no float ever touches money.
* **AOV** — paid GMV / paid checkouts, rounded half-up to a whole ngwee (integer math).
* **payment reconciliation** — per day, successful payments must equal paid checkouts
  (one success per group) and their amounts must equal the groups' ``total_ngwee``. A
  mismatch is reported as a data-quality flag; nothing is corrected. Cash is not part of
  this check, because it has no payment row.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Final

from app.services.analytics.reporting_day import REPORTING_TZ_NAME
from app.services.orders.audit import run_sql_script, sql_literal

STATEMENT_TIMEOUT: Final = "10s"
MAX_RANGE_DAYS: Final = 366

# The successful online payment of order ``o``'s checkout, and the collection of its cash (or
# of a payment at the door). All collections of one order share one ledger key, so this is
# true at most once per order.
PAYMENT_SUCCEEDED_SQL: Final = (
    "EXISTS (SELECT 1 FROM public.payments p "
    "WHERE p.checkout_group_id = o.checkout_group_id AND p.status = 'success')"
)
CASH_COLLECTED_SQL: Final = (
    "EXISTS (SELECT 1 FROM public.ledger_transactions clt "
    "WHERE clt.idempotency_key = 'cod-collect-' || o.id::text)"
)
PAID_SQL: Final = f"({PAYMENT_SUCCEEDED_SQL} OR {CASH_COLLECTED_SQL})"

_COLUMNS: Final = (
    "day",
    "checkouts_started",
    "orders_placed",
    "orders_cancelled",
    "orders_paid",
    "paid_checkouts",
    "payments_succeeded",
    "payments_succeeded_ngwee",
    "paid_checkout_total_ngwee",
    "gmv_paid_ngwee",
)


@dataclass(frozen=True, slots=True)
class CommercialDay:
    day: date
    checkouts_started: int
    orders_placed: int
    orders_cancelled: int
    orders_paid: int
    paid_checkouts: int
    payments_succeeded: int
    payments_succeeded_ngwee: int
    paid_checkout_total_ngwee: int
    gmv_paid_ngwee: int
    # Checkouts settled in cash, already included in ``paid_checkouts``.
    cash_checkouts: int = 0

    @property
    def payment_mismatch(self) -> bool:
        return (
            self.payments_succeeded != self.paid_checkouts - self.cash_checkouts
            or self.payments_succeeded_ngwee != self.paid_checkout_total_ngwee
        )


@dataclass(frozen=True, slots=True)
class CommercialSummary:
    start: date
    end: date
    checkouts_started: int
    orders_placed: int
    orders_cancelled: int
    orders_paid: int
    paid_checkouts: int
    payments_succeeded: int
    payments_succeeded_ngwee: int
    gmv_paid_ngwee: int
    aov_ngwee: int | None
    reconciled: bool
    mismatch_days: list[date] = field(default_factory=list)
    days: list[CommercialDay] = field(default_factory=list)


def _validate_range(start: date, end: date) -> None:
    if end < start:
        raise ValueError("end must not be before start")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ValueError(f"range exceeds {MAX_RANGE_DAYS} days")


def _cash_cte(start: date, end: date) -> str:
    """Collected cash orders per Lusaka day, leaving out checkouts that were paid online."""
    tz = sql_literal(REPORTING_TZ_NAME)
    first = f"({sql_literal(start.isoformat())}::date)"
    last = f"({sql_literal(end.isoformat())}::date + 1)"
    return (
        f"cash AS (SELECT (o.created_at AT TIME ZONE {tz})::date AS day, count(*) AS orders, "
        "count(DISTINCT o.checkout_group_id) AS checkouts, "
        "coalesce(sum(o.delivery_fee_ngwee + coalesce((SELECT "
        "sum(oi.qty::bigint * oi.unit_price_ngwee) FROM public.order_items oi "
        "WHERE oi.order_id = o.id), 0)) FILTER (WHERE o.status <> 'cancelled'), 0)::bigint "
        "AS gmv_ngwee FROM public.orders o "
        f"WHERE o.created_at >= ({first}::timestamp AT TIME ZONE {tz}) "
        f"AND o.created_at < ({last}::timestamp AT TIME ZONE {tz}) "
        f"AND {CASH_COLLECTED_SQL} AND NOT {PAYMENT_SUCCEEDED_SQL} GROUP BY 1)"
    )


def commercial_daily(start: date, end: date) -> list[CommercialDay]:
    """One row per Lusaka reporting day in ``[start, end]`` (zero-filled)."""
    _validate_range(start, end)
    script = (
        "BEGIN;\n"
        f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}';\n"
        f"WITH {_cash_cte(start, end)} "
        "SELECT concat_ws('|', " + ", ".join(f"d.{column}" for column in _COLUMNS) + ", "
        "coalesce(cash.orders, 0), coalesce(cash.checkouts, 0), coalesce(cash.gmv_ngwee, 0)) "
        "FROM public.analytics_commercial_daily("
        f"{sql_literal(start.isoformat())}::date, {sql_literal(end.isoformat())}::date) d "
        "LEFT JOIN cash ON cash.day = d.day ORDER BY d.day;\n"
        "COMMIT;\n"
    )
    result = run_sql_script(script)
    if not result.ok:
        raise RuntimeError(f"commercial metrics query failed: {result.error}")
    days: list[CommercialDay] = []
    for row in result.rows:
        parts = row.strip().split("|")
        if len(parts) != len(_COLUMNS) + 3:
            continue
        cash_orders, cash_checkouts, cash_gmv = (int(part) for part in parts[10:])
        days.append(
            CommercialDay(
                day=date.fromisoformat(parts[0]),
                checkouts_started=int(parts[1]),
                orders_placed=int(parts[2]),
                orders_cancelled=int(parts[3]),
                orders_paid=int(parts[4]) + cash_orders,
                paid_checkouts=int(parts[5]) + cash_checkouts,
                payments_succeeded=int(parts[6]),
                payments_succeeded_ngwee=int(parts[7]),
                paid_checkout_total_ngwee=int(parts[8]),
                gmv_paid_ngwee=int(parts[9]) + cash_gmv,
                cash_checkouts=cash_checkouts,
            )
        )
    return days


def average_ngwee(total_ngwee: int, count: int) -> int | None:
    """Integer mean rounded half-up; ``None`` when there is nothing to average."""
    if count <= 0:
        return None
    return (2 * total_ngwee + count) // (2 * count)


def summarize(start: date, end: date, days: list[CommercialDay]) -> CommercialSummary:
    gmv = sum(d.gmv_paid_ngwee for d in days)
    paid_checkouts = sum(d.paid_checkouts for d in days)
    mismatch_days = [d.day for d in days if d.payment_mismatch]
    return CommercialSummary(
        start=start,
        end=end,
        checkouts_started=sum(d.checkouts_started for d in days),
        orders_placed=sum(d.orders_placed for d in days),
        orders_cancelled=sum(d.orders_cancelled for d in days),
        orders_paid=sum(d.orders_paid for d in days),
        paid_checkouts=paid_checkouts,
        payments_succeeded=sum(d.payments_succeeded for d in days),
        payments_succeeded_ngwee=sum(d.payments_succeeded_ngwee for d in days),
        gmv_paid_ngwee=gmv,
        aov_ngwee=average_ngwee(gmv, paid_checkouts),
        reconciled=not mismatch_days,
        mismatch_days=mismatch_days,
        days=days,
    )


def commercial_summary(start: date, end: date) -> CommercialSummary:
    return summarize(start, end, commercial_daily(start, end))


def previous_period(start: date, end: date) -> tuple[date, date]:
    """The equally long window immediately before ``[start, end]`` (for deltas)."""
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)
