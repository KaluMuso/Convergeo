"""Receipt PDF layout: long line lists must not overlap the fixed footer band."""

from __future__ import annotations

import re
from typing import Any

from app.services.invoicing.builder import InvoiceInputLine, build_invoice_payload
from app.services.invoicing.pdf import render_invoice_pdf

ORDER_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"


def _pdf_page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", pdf))


def _long_receipt_snapshot(*, item_count: int) -> dict[str, Any]:
    lines = tuple(InvoiceInputLine(f"Line item {index}", 1, 1_000) for index in range(item_count))
    payload = build_invoice_payload(
        kind="receipt",
        series="RCT-2026",
        invoice_no=42,
        order_id=ORDER_ID,
        lines=lines,
        seller_tpin="1000000000",
        vat_flag=False,
    )
    snapshot = payload.to_snapshot()
    meta = dict(snapshot.get("meta") or {})
    meta["buyer_name"] = "Mwila Banda"
    meta["payment"] = {
        "rail": "mtn",
        "reference": "pay-mt-demo-001",
        "paid_at": "2026-07-10T10:00:00Z",
    }
    snapshot["meta"] = meta
    return snapshot


def test_short_receipt_stays_on_one_page() -> None:
    pdf = render_invoice_pdf(_long_receipt_snapshot(item_count=3))
    assert pdf.startswith(b"%PDF-")
    assert _pdf_page_count(pdf) == 1


def test_receipt_with_31_items_paginates_and_keeps_escrow_and_footer() -> None:
    pdf = render_invoice_pdf(_long_receipt_snapshot(item_count=31))
    assert _pdf_page_count(pdf) >= 2
    plain = pdf.replace(b"\\(", b"(").replace(b"\\)", b")")
    assert b"held by Convergeo" in plain
    assert b"Convergeo Online Services" in plain
    assert b"Payment receipt (not a tax invoice)" in plain