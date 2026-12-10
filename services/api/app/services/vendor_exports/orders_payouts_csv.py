"""Combined vendor orders + payouts CSV for a Lusaka calendar date range."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

from app.errors import AppError
from app.services.notifications.templates.whatsapp import format_k

LUSAKA_TZ = ZoneInfo("Africa/Lusaka")
MAX_RANGE_DAYS = 366
MAX_EXPORT_ROWS = 50_000

_FORMULA_PREFIXES: Final = ("=", "+", "-", "@", "\t", "\r")

CSV_HEADERS: tuple[str, ...] = (
    "row_type",
    "record_id",
    "created_at",
    "status",
    "fulfilment",
    "rail",
    "amount_ngwee",
    "amount_k",
    "reference",
)

def lusaka_day_range_bounds(*, from_day: date, to_day: date) -> tuple[datetime, datetime]:
    """UTC instants for [from_day 00:00 Lusaka, to_day+1 00:00 Lusaka)."""
    start_lusaka = datetime(
        from_day.year,
        from_day.month,
        from_day.day,
        tzinfo=LUSAKA_TZ,
    )
    end_lusaka = datetime(
        to_day.year,
        to_day.month,
        to_day.day,
        tzinfo=LUSAKA_TZ,
    ) + timedelta(days=1)
    return start_lusaka.astimezone(UTC), end_lusaka.astimezone(UTC)


def validate_export_date_range(
    *,
    from_day: date,
    to_day: date,
    today_lusaka: date | None = None,
) -> None:
    if from_day > to_day:
        raise AppError(
            code="export.invalid_date_range",
            message="from must be on or before to",
            http_status=400,
            details={"message_key": "vendor.payouts.exportOrdersPayouts.errors.invalidRange"},
        )
    span_days = (to_day - from_day).days
    if span_days > MAX_RANGE_DAYS:
        raise AppError(
            code="export.range_too_long",
            message=f"Date range must be at most {MAX_RANGE_DAYS} days",
            http_status=400,
            details={"message_key": "vendor.payouts.exportOrdersPayouts.errors.rangeTooLong"},
        )
    today = today_lusaka
    if today is None:
        today = datetime.now(tz=UTC).astimezone(LUSAKA_TZ).date()
    if to_day > today:
        raise AppError(
            code="export.future_end_date",
            message="to must not be in the future",
            http_status=400,
            details={"message_key": "vendor.payouts.exportOrdersPayouts.errors.futureEnd"},
        )


def export_filename(*, from_day: date, to_day: date) -> str:
    return f"orders-payouts-{from_day.isoformat()}_{to_day.isoformat()}.csv"


def csv_cell(value: Any) -> str:
    """Neutralise spreadsheet formula injection for string cells."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def ensure_export_row_cap(*, order_count: int, payout_count: int) -> None:
    total = order_count + payout_count
    if total > MAX_EXPORT_ROWS:
        raise AppError(
            code="export.too_many_rows",
            message=f"Export exceeds the maximum of {MAX_EXPORT_ROWS} rows",
            http_status=400,
            details={
                "message_key": "vendor.payouts.exportOrdersPayouts.errors.tooManyRows",
                "max_rows": MAX_EXPORT_ROWS,
                "row_count": total,
            },
        )


def to_iso_timestamp(value: str) -> str:
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat()


def order_line_total_ngwee(items: list[dict[str, Any]], delivery_fee_ngwee: int) -> int:
    subtotal = 0
    for row in items:
        subtotal += int(row["qty"]) * int(row["unit_price_ngwee"])
    return subtotal + int(delivery_fee_ngwee)


def build_orders_payouts_csv(
    *,
    orders: list[dict[str, Any]],
    order_items_by_order: dict[str, list[dict[str, Any]]],
    payouts: list[dict[str, Any]],
) -> str:
    rows: list[list[str]] = []

    for order in orders:
        order_id = str(order["id"])
        items = order_items_by_order.get(order_id, [])
        amount_ngwee = order_line_total_ngwee(
            items,
            int(order.get("delivery_fee_ngwee") or 0),
        )
        rows.append(
            [
                "order",
                csv_cell(order_id),
                csv_cell(to_iso_timestamp(str(order["created_at"]))),
                csv_cell(order.get("status") or ""),
                csv_cell(order.get("fulfilment") or ""),
                "",
                str(amount_ngwee),
                format_k(amount_ngwee),
                "",
            ]
        )

    for payout in payouts:
        amount_ngwee = int(payout["amount_ngwee"])
        rows.append(
            [
                "payout",
                csv_cell(payout["id"]),
                csv_cell(to_iso_timestamp(str(payout["created_at"]))),
                csv_cell(payout.get("status") or ""),
                "",
                csv_cell(payout.get("rail") or ""),
                str(amount_ngwee),
                format_k(amount_ngwee),
                csv_cell(payout.get("lenco_reference") or ""),
            ]
        )

    def _sort_key(cols: list[str]) -> str:
        return cols[2]

    rows.sort(key=_sort_key)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(list(CSV_HEADERS))
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()