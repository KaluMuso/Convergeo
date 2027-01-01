"""Vendor order export as CSV that opens cleanly in Excel, Sage and SAP (#1333).

Format choices (one line per order line, so a sum of ``line_total_zmw`` is the order total):

* UTF-8 with a byte order mark: Excel reads a BOM-less file as a legacy code page and
  garbles non-ASCII names; Sage and SAP loaders accept the BOM.
* Comma delimiter, CRLF line ends, double quotes only where needed (RFC 4180).
* Stable English snake_case headers, one header row, no blank rows, no totals row.
* Dates as ISO 8601 (``2026-12-25``, ``2026-12-25T08:30:00Z``); never locale dates.
* Money twice: exact integer ``*_ngwee`` and a ``*_zmw`` decimal with a dot, two places,
  no thousands separator, built with ``Decimal`` (never float).
* Text a spreadsheet would run as a formula (``= + - @``, tab, CR, LF at the start, or right
  after a semicolon) gets an apostrophe, and line breaks inside text become spaces, so a
  hostile product title can never execute in Excel or Sheets and importers get one-line cells.
* ``line_total_*`` of every line of an order adds up to what the shopper was charged: items,
  plus a ``delivery`` line, minus a ``discount`` line when a coupon was used.
* Whether money was received, refunded or collected in cash is not in this file: the order
  ``status`` and ``payment_method`` are. Use the payout statement and the ledger for money.
* Product orders only: a ticket order's platform fee is not a line here.

Payout and fee columns are deliberately absent: payout data stays a separate, reviewed export.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final
from zoneinfo import ZoneInfo

UTF8_BOM: Final = "\ufeff"
LUSAKA_TZ: Final = ZoneInfo("Africa/Lusaka")
CURRENCY: Final = "ZMW"

HEADER: Final = (
    "order_id",
    "order_date",
    "created_at",
    "status",
    "fulfilment",
    "payment_method",
    "line_number",
    "line_type",
    "line_id",
    "description",
    "quantity",
    "unit_price_ngwee",
    "unit_price_zmw",
    "line_total_ngwee",
    "line_total_zmw",
    "currency",
)

_FORMULA_PREFIXES: Final = ("=", "+", "-", "@", "\t", "\r", "\n")
_AFTER_SEMICOLON: Final = re.compile(r";(?=[\s\"']*[=+\-@])")
_LINE_BREAKS: Final = re.compile(r"[\r\n\t]+")


def safe_text(value: object) -> str:
    """Text cell; anything a spreadsheet could evaluate is made literal."""
    if value is None:
        return ""
    text = str(value)
    text = _clean_inner(text)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def _clean_inner(text: str) -> str:
    return _AFTER_SEMICOLON.sub(";'", _LINE_BREAKS.sub(" ", text)).strip()


def ngwee_to_zmw(ngwee: int) -> str:
    """Exact decimal string, e.g. 123456 -> '1234.56'. Negative amounts keep their sign."""
    return str((Decimal(int(ngwee)) / Decimal(100)).quantize(Decimal("0.01")))


def _parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _line_row(
    order: dict[str, Any],
    *,
    number: int,
    line_type: str,
    line_id: str,
    description: str,
    qty: int,
    unit_ngwee: int,
) -> list[str]:
    created = _parse_utc(str(order["created_at"]))
    total = qty * unit_ngwee
    return [
        safe_text(order["id"]),
        created.astimezone(LUSAKA_TZ).date().isoformat(),
        created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        safe_text(order["status"]),
        safe_text(order["fulfilment"]),
        "cash_on_delivery" if order.get("cod") else "online",
        str(number),
        line_type,
        safe_text(line_id),
        safe_text(description),
        str(qty),
        str(unit_ngwee),
        ngwee_to_zmw(unit_ngwee),
        str(total),
        ngwee_to_zmw(total),
        CURRENCY,
    ]


def build_rows(
    orders: Iterable[dict[str, Any]],
    items_by_order: dict[str, list[dict[str, Any]]],
) -> list[list[str]]:
    """Item lines, then a ``delivery`` line and a ``discount`` line when the order has them."""
    rows: list[list[str]] = []
    for order in orders:
        order_id = str(order["id"])
        number = 0
        for item in sorted(items_by_order.get(order_id, []), key=lambda r: str(r.get("id"))):
            number += 1
            rows.append(
                _line_row(
                    order,
                    number=number,
                    line_type="item",
                    line_id=str(item["id"]),
                    description=str(item.get("title_snapshot") or "Item"),
                    qty=int(item["qty"]),
                    unit_ngwee=int(item["unit_price_ngwee"]),
                )
            )
        fee = int(order.get("delivery_fee_ngwee") or 0)
        if fee > 0:
            number += 1
            rows.append(
                _line_row(
                    order,
                    number=number,
                    line_type="delivery",
                    line_id="",
                    description="Delivery fee",
                    qty=1,
                    unit_ngwee=fee,
                )
            )
        discount = int(order.get("coupon_discount_ngwee") or 0)
        if discount > 0:
            number += 1
            rows.append(
                _line_row(
                    order,
                    number=number,
                    line_type="discount",
                    line_id="",
                    description="Coupon discount",
                    qty=1,
                    unit_ngwee=-discount,
                )
            )
    return rows


def render_csv(rows: Iterable[list[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    return UTF8_BOM + buffer.getvalue()
