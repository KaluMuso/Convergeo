"""Receipt and tax-invoice payload builders (VAT-off compliant at launch)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.services.invoicing.allocation import allocate_and_persist_invoice

# Series prefixes. The stored series is "<prefix>-<year>" (Lusaka year at issue), so the
# gap-free counter restarts each year and a number reads RCT-2026-000001 / INV-2026-000001.
RECEIPT_SERIES = "RCT"
# No "Tax invoice" wording until we fiscalise. Series INV renders as a receipt (King, 9 Dec).
TAX_INVOICE_SERIES = "INV"
CREDIT_NOTE_SERIES = "CRN"  # reserved: refunds/cancellations, never delete an invoice
VAT_ENABLED_AT_LAUNCH = False
VAT_RATE_BPS_AT_LAUNCH = 0
# Placeholder number before atomic allocation; the real gapless number is
# assigned inside the allocate+insert transaction (see _persist_invoice).
_UNALLOCATED_INVOICE_NO = 0


def series_for(prefix: str, at: datetime | None = None) -> str:
    """``RCT`` -> ``RCT-2026`` using the Africa/Lusaka (UTC+2) calendar year."""
    moment = (at or datetime.now(tz=UTC)).astimezone(UTC) + timedelta(hours=2)
    return f"{prefix}-{moment.year}"


@dataclass(frozen=True, slots=True)
class InvoiceInputLine:
    description: str
    qty: int
    unit_price_ngwee: int
    #: Discount line (coupon): rendered as a negative line total.
    is_discount: bool = False


@dataclass(frozen=True, slots=True)
class InvoiceLine:
    description: str
    qty: int
    unit_price_ngwee: int
    line_total_ngwee: int
    vat_rate_bps: int
    vat_ngwee: int


@dataclass(frozen=True, slots=True)
class InvoicePayload:
    kind: Literal["receipt", "invoice"]
    series: str
    invoice_no: int
    invoice_id: str
    order_id: str
    payment_id: str | None
    issued_at: datetime
    seller_tpin: str | None
    vat_flag: bool
    subtotal_ngwee: int
    vat_ngwee: int
    total_ngwee: int
    lines: tuple[InvoiceLine, ...]
    #: Display facts frozen at issue time (shop, buyer, payment); see ``issue.load_invoice_meta``.
    meta: dict[str, Any] = field(default_factory=dict)

    def to_snapshot(self) -> dict[str, Any]:
        return {
            "schema": 2,
            "kind": self.kind,
            "series": self.series,
            "invoice_no": self.invoice_no,
            "order_id": self.order_id,
            "payment_id": self.payment_id,
            "issued_at": self.issued_at.isoformat(),
            "seller_tpin": self.seller_tpin,
            "vat_flag": self.vat_flag,
            "subtotal_ngwee": self.subtotal_ngwee,
            "vat_ngwee": self.vat_ngwee,
            "total_ngwee": self.total_ngwee,
            "lines": [
                {
                    "description": line.description,
                    "qty": line.qty,
                    "unit_price_ngwee": line.unit_price_ngwee,
                    "line_total_ngwee": line.line_total_ngwee,
                    "vat_rate_bps": line.vat_rate_bps,
                    "vat_ngwee": line.vat_ngwee,
                }
                for line in self.lines
            ],
            "meta": self.meta,
        }


def _line_total_ngwee(qty: int, unit_price_ngwee: int) -> int:
    if qty < 1:
        raise ValueError("qty must be at least 1")
    if unit_price_ngwee < 0:
        raise ValueError("unit_price_ngwee must be non-negative")
    return qty * unit_price_ngwee


def _build_lines(
    input_lines: tuple[InvoiceInputLine, ...],
    *,
    vat_flag: bool,
) -> tuple[InvoiceLine, ...]:
    vat_rate_bps = VAT_RATE_BPS_AT_LAUNCH if vat_flag else 0
    built: list[InvoiceLine] = []
    for item in input_lines:
        line_total = _line_total_ngwee(item.qty, item.unit_price_ngwee)
        if item.is_discount:
            line_total = -line_total
        line_vat = (line_total * vat_rate_bps) // 10_000 if vat_flag else 0  # VAT off at launch
        built.append(
            InvoiceLine(
                description=item.description,
                qty=item.qty,
                unit_price_ngwee=item.unit_price_ngwee,
                line_total_ngwee=line_total,
                vat_rate_bps=vat_rate_bps,
                vat_ngwee=line_vat,
            )
        )
    return tuple(built)


def build_invoice_payload(
    *,
    kind: Literal["receipt", "invoice"],
    series: str,
    invoice_no: int,
    order_id: str,
    lines: tuple[InvoiceInputLine, ...],
    payment_id: str | None = None,
    seller_tpin: str | None = None,
    issued_at: datetime | None = None,
    vat_flag: bool = VAT_ENABLED_AT_LAUNCH,
    meta: dict[str, Any] | None = None,
) -> InvoicePayload:
    """Build a ZRA-ready invoice payload (VAT columns present; zeroed when VAT off)."""
    invoice_lines = _build_lines(lines, vat_flag=vat_flag)
    subtotal = sum(line.line_total_ngwee for line in invoice_lines)
    vat_total = sum(line.vat_ngwee for line in invoice_lines)
    return InvoicePayload(
        kind=kind,
        series=series,
        invoice_no=invoice_no,
        invoice_id=str(uuid.uuid4()),
        order_id=order_id,
        payment_id=payment_id,
        issued_at=issued_at or datetime.now(tz=UTC),
        seller_tpin=seller_tpin,
        vat_flag=vat_flag,
        subtotal_ngwee=subtotal,
        vat_ngwee=vat_total,
        total_ngwee=subtotal + vat_total,
        lines=invoice_lines,
        meta=dict(meta or {}),
    )


def _persist_invoice(payload: InvoicePayload) -> InvoicePayload:
    """Allocate a gapless number and insert the invoice row in ONE transaction.

    Delegates to :func:`allocate_and_persist_invoice`, which consumes the series
    number and persists the row atomically — the number is rolled back if the
    insert fails, so the sequence never gains a gap. Returns the payload with the
    actually-allocated ``invoice_no`` stamped in.
    """
    allocated_no = allocate_and_persist_invoice(
        series=payload.series,
        invoice_id=payload.invoice_id,
        order_id=payload.order_id,
        snapshot=payload.to_snapshot(),
        vat_flag=payload.vat_flag,
        vat_ngwee=payload.vat_ngwee,
    )
    return replace(payload, invoice_no=allocated_no)


def issue_receipt(
    *,
    order_id: str,
    lines: tuple[InvoiceInputLine, ...],
    payment_id: str,
    seller_tpin: str | None = None,
    meta: dict[str, Any] | None = None,
) -> InvoicePayload:
    """Issue a payment-success receipt with a gapless sequential number."""
    payload = build_invoice_payload(
        kind="receipt",
        series=series_for(RECEIPT_SERIES),
        invoice_no=_UNALLOCATED_INVOICE_NO,
        order_id=order_id,
        lines=lines,
        payment_id=payment_id,
        seller_tpin=seller_tpin,
        vat_flag=VAT_ENABLED_AT_LAUNCH,
        meta=meta,
    )
    return _persist_invoice(payload)


def issue_tax_invoice(
    *,
    order_id: str,
    lines: tuple[InvoiceInputLine, ...],
    seller_tpin: str | None = None,
    meta: dict[str, Any] | None = None,
) -> InvoicePayload:
    """Issue order-completion invoice data with a gapless sequential number."""
    payload = build_invoice_payload(
        kind="invoice",
        series=series_for(TAX_INVOICE_SERIES),
        invoice_no=_UNALLOCATED_INVOICE_NO,
        order_id=order_id,
        lines=lines,
        seller_tpin=seller_tpin,
        vat_flag=VAT_ENABLED_AT_LAUNCH,
        meta=meta,
    )
    return _persist_invoice(payload)
