"""Receipt / invoice PDF renderer (reportlab, VAT-flag-aware).

Renders from the persisted snapshot (``builder.InvoicePayload.to_snapshot()``) so a
document never changes after issue. Money is integer ngwee; ``format_k`` uses integer
arithmetic only (never float). Old schema-1 snapshots (no ``meta``) still render.

King's wording (6 Dec 2026): the shop's name leads the page; the payment document is
titled "Payment receipt (not a tax invoice)" on every series (King, 9 Dec: no "Invoice" or
"Tax invoice" title until we fiscalise via ZRA Smart Invoice); the marketplace line names
Convergeo / Convergeo Online Services.
"""

from __future__ import annotations

import base64
import io
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

_MARK_PATH = Path(__file__).parent / "assets" / "vergeo5-mark.png"
_MARGIN = 40.0
_RIGHT = A4[0] - _MARGIN
_LUSAKA = timedelta(hours=2)  # Africa/Lusaka is UTC+2, no DST

# King 9 Dec (zra-go): until we fiscalise through ZRA Smart Invoice, NO customer document is
# titled "Invoice" or "Tax invoice". Every series renders as a receipt; the seller issues the
# tax invoice. The series prefix (RCT/INV/CRN) only affects numbering.
_RECEIPT_TITLE = "Payment receipt (not a tax invoice)"
_TITLE = {
    "RCT": _RECEIPT_TITLE,
    "INV": _RECEIPT_TITLE,
    "CRN": "Credit note (not a tax credit note)",
}
_NOT_TAX_INVOICE_NOTE = (
    "This is not a tax invoice. The seller issues the tax invoice for this sale."
)
_RAIL_LABEL = {
    "mtn": "MTN Mobile Money",
    "airtel": "Airtel Mobile Money",
    "zamtel": "Zamtel Mobile Money",
    "card": "Card",
    "cod": "Cash on delivery",
}
_TPIN_MISSING = "TPIN not yet provided"
_ESCROW_NOTE = (
    "Your payment is held by Convergeo through our licensed payment provider, Lenco, "
    "and is not paid to the shop until your order is completed."
)


def format_k(ngwee: int) -> str:
    """Render integer ngwee as ``K1,234.56`` (integer math only — never float)."""
    if not isinstance(ngwee, int) or isinstance(ngwee, bool):
        raise TypeError("ngwee must be an integer")
    sign = "-" if ngwee < 0 else ""
    major, minor = divmod(abs(ngwee), 100)
    return f"{sign}K{major:,}.{minor:02d}"


def _invoice_no_display(series: str, invoice_no: int) -> str:
    return f"{series}-{invoice_no:06d}"


def _safe(text: object) -> str:
    """Built-in Helvetica is WinAnsi: replace anything it cannot draw."""
    return str(text if text is not None else "").encode("cp1252", "replace").decode("cp1252")


def _lusaka(value: object) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return (parsed.astimezone(UTC) + _LUSAKA).strftime("%d %b %Y, %H:%M")


def _wrap(canvas: Canvas, text: str, font: str, size: float, width: float) -> list[str]:
    words = _safe(text).split()
    out: list[str] = []
    line = ""
    for word in words:
        trial = f"{line} {word}".strip()
        if canvas.stringWidth(trial, font, size) <= width:
            line = trial
        else:
            if line:
                out.append(line)
            line = word
    if line:
        out.append(line)
    return out or [""]


def _draw_logo_png(canvas: Canvas, b64: str | None, x: float, y: float, box: float) -> bool:
    if not b64:
        return False
    try:
        reader = ImageReader(io.BytesIO(base64.b64decode(b64)))
        canvas.drawImage(
            reader, x, y, width=box, height=box, preserveAspectRatio=True, anchor="sw", mask="auto"
        )
    except Exception:
        return False  # a bad logo never blocks the document
    return True


def render_invoice_pdf(
    snapshot: Mapping[str, Any],
    *,
    vat_enabled: bool | None = None,
) -> bytes:
    """Render a snapshot to PDF bytes.

    ``vat_enabled`` defaults to the snapshot's ``vat_flag`` (False at launch).
    """
    vat_on = bool(snapshot.get("vat_flag")) if vat_enabled is None else vat_enabled
    meta: Mapping[str, Any] = snapshot.get("meta") or {}
    seller: Mapping[str, Any] = meta.get("seller") or {}
    platform: Mapping[str, Any] = meta.get("platform") or {}
    payment: Mapping[str, Any] = meta.get("payment") or {}
    series = str(snapshot.get("series", ""))
    number = _invoice_no_display(series, int(snapshot.get("invoice_no", 0)))
    title = _TITLE.get(series.split("-", 1)[0], _RECEIPT_TITLE)

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4, pageCompression=0, invariant=1)
    canvas.setTitle(f"{title} {number}")
    canvas.setAuthor("Convergeo")
    top = A4[1] - _MARGIN

    # Header: Convergeo mark + name (left), shop logo (right), shop name leads the page.
    y = top - 36
    if _MARK_PATH.exists():
        canvas.drawImage(str(_MARK_PATH), _MARGIN, y, width=36, height=36, mask="auto")
    canvas.setFont("Helvetica-Bold", 14)
    canvas.drawString(_MARGIN + 44, y + 12, "Convergeo")
    _draw_logo_png(canvas, seller.get("logo_png_b64"), _RIGHT - 60, y - 4, 60)

    y -= 34
    canvas.setFont("Helvetica-Bold", 20)
    canvas.drawString(_MARGIN, y, _safe(seller.get("name") or "Convergeo shop")[:48])
    y -= 16
    canvas.setFont("Helvetica", 9)
    seller_tpin_line = (
        f"Seller TPIN (as provided by seller): {seller['tpin']}"
        if seller.get("tpin")
        else f"Seller TPIN: {_TPIN_MISSING}"
    )
    canvas.drawString(_MARGIN, y, _safe(seller_tpin_line))
    if seller.get("smart_invoice_no"):
        y -= 13
        canvas.drawString(
            _MARGIN, y, _safe(f"ZRA Smart Invoice no: {str(seller['smart_invoice_no'])[:64]}")
        )
    y -= 13
    marketplace = platform.get("marketplace_line") or (
        "Sold via Convergeo (Convergeo Online Services), marketplace and payment collector"
    )
    canvas.drawString(_MARGIN, y, _safe(marketplace))

    # Title block.
    y -= 30
    canvas.setFont("Helvetica-Bold", 16)
    canvas.drawString(_MARGIN, y, _safe(title))
    canvas.setFont("Helvetica", 10)
    canvas.drawRightString(_RIGHT, y, _safe(f"No: {number}"))
    y -= 13
    canvas.setFont("Helvetica-Oblique", 9)
    canvas.drawString(_MARGIN, y, _safe(_NOT_TAX_INVOICE_NOTE))
    canvas.setFont("Helvetica", 10)
    y -= 14
    canvas.drawString(_MARGIN, y, _safe(f"Issued: {_lusaka(snapshot.get('issued_at'))} (Lusaka)"))
    order_ref = str(meta.get("order_ref") or snapshot.get("order_id", ""))
    canvas.drawRightString(_RIGHT, y, _safe(f"Order: {order_ref[:8]}"))
    y -= 14
    if meta.get("buyer_name"):
        canvas.drawString(_MARGIN, y, _safe(f"Customer: {meta['buyer_name']}"))
        y -= 14

    # Lines table.
    y -= 10
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(_MARGIN, y, "Item")
    canvas.drawRightString(_RIGHT - 190, y, "Qty")
    canvas.drawRightString(_RIGHT - 90, y, "Unit")
    canvas.drawRightString(_RIGHT, y, "Total")
    y -= 4
    canvas.line(_MARGIN, y, _RIGHT, y)
    canvas.setFont("Helvetica", 9)
    raw_lines: Sequence[Any] = snapshot.get("lines", []) or []
    for item in raw_lines:
        for index, text in enumerate(
            _wrap(canvas, str(item.get("description", "")), "Helvetica", 9, 280)
        ):
            y -= 13
            canvas.drawString(_MARGIN, y, text)
            if index == 0:
                canvas.drawRightString(_RIGHT - 190, y, str(int(item.get("qty", 0))))
                canvas.drawRightString(
                    _RIGHT - 90, y, format_k(int(item.get("unit_price_ngwee", 0)))
                )
                canvas.drawRightString(_RIGHT, y, format_k(int(item.get("line_total_ngwee", 0))))
    y -= 6
    canvas.line(_MARGIN, y, _RIGHT, y)

    # Totals (VAT line stays; flag off => "not charged").
    y -= 15
    canvas.drawRightString(_RIGHT - 90, y, "Subtotal:")
    canvas.drawRightString(_RIGHT, y, format_k(int(snapshot.get("subtotal_ngwee", 0))))
    y -= 13
    if vat_on:
        canvas.drawRightString(_RIGHT - 90, y, "VAT:")
        canvas.drawRightString(_RIGHT, y, format_k(int(snapshot.get("vat_ngwee", 0))))
    else:
        canvas.drawRightString(_RIGHT, y, "VAT, if any, is shown on the seller's tax invoice")
    y -= 17
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawRightString(_RIGHT - 90, y, "Total:")
    canvas.drawRightString(_RIGHT, y, format_k(int(snapshot.get("total_ngwee", 0))))

    # Payment block.
    y -= 30
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(_MARGIN, y, "Payment")
    canvas.setFont("Helvetica", 9)
    rail = payment.get("rail")
    if rail:
        y -= 13
        canvas.drawString(_MARGIN, y, _safe(f"Method: {_RAIL_LABEL.get(str(rail), str(rail))}"))
    if payment.get("reference"):
        y -= 13
        canvas.drawString(_MARGIN, y, _safe(f"Reference: {payment['reference']}"))
    if payment.get("paid_at"):
        y -= 13
        canvas.drawString(_MARGIN, y, _safe(f"Paid: {_lusaka(payment['paid_at'])} (Lusaka)"))
    if series.startswith("RCT"):
        for text in _wrap(canvas, _ESCROW_NOTE, "Helvetica", 9, _RIGHT - _MARGIN):
            y -= 13
            canvas.drawString(_MARGIN, y, text)

    # Footer: platform details.
    fy = _MARGIN + 28
    canvas.setFont("Helvetica", 8)
    legal = platform.get("legal_name") or "Convergeo Online Services"
    parts = [f"{platform.get('brand') or 'Convergeo'} - {legal}"]
    if platform.get("address"):
        parts.append(str(platform["address"]))
    canvas.drawString(_MARGIN, fy, _safe(" | ".join(parts)))
    reg = [f"PACRA {platform['pacra']}"] if platform.get("pacra") else []
    if platform.get("tpin"):
        reg.append(f"TPIN {platform['tpin']}")
    reg.append(str(platform.get("support_email") or "support@vergeo5.com"))
    canvas.drawString(_MARGIN, fy - 11, _safe(" | ".join(reg)))

    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def invoice_filename(snapshot: Mapping[str, Any]) -> str:
    series = str(snapshot.get("series", "INV"))
    invoice_no = int(snapshot.get("invoice_no", 0))
    return f"receipt-{_invoice_no_display(series, invoice_no)}.pdf"
