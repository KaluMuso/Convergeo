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

def _page_texts(pdf: bytes) -> list[str]:
    """Text drawn on each page (content streams are uncompressed; one per page)."""
    pages: list[str] = []
    for stream in re.findall(rb"stream\r?\n(.*?)endstream", pdf, re.S):
        if b" Tj" not in stream:
            continue
        shown = re.findall(rb"\((.*?)\) Tj", stream)
        pages.append(" | ".join(part.decode("latin-1") for part in shown))
    return pages


def test_every_item_and_total_present_with_total_on_last_page_around_the_boundary() -> None:
    for item_count in range(80, 92):
        pdf = render_invoice_pdf(_long_receipt_snapshot(item_count=item_count))
        pages = _page_texts(pdf)
        assert len(pages) == _pdf_page_count(pdf), item_count
        joined = " ".join(pages)
        for index in range(item_count):
            assert f"Line item {index}" in joined, (item_count, index)
        assert "Total:" in pages[-1], item_count
        # Payment block sits with the totals, never alone on a later page.
        assert "Payment" in pages[-1] and "held by Convergeo" in joined, item_count
        # Every page carries the footer; no continuation page without items.
        for page in pages:
            assert "Convergeo Online Services" in page, item_count
        for page in pages[1:]:
            if "Items (continued)" in page:
                assert "Line item" in page, item_count


def test_single_row_taller_than_a_page_still_draws_on_the_page() -> None:
    snapshot = _long_receipt_snapshot(item_count=2)
    snapshot["lines"][0]["description"] = " ".join(f"word{index}" for index in range(2_500))
    pdf = render_invoice_pdf(snapshot)
    pages = _page_texts(pdf)
    assert len(pages) >= 2
    joined = " ".join(pages)
    assert "word0" in joined and "word2499" in joined
    assert "Total:" in pages[-1]
