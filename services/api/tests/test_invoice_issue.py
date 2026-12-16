"""Invoice issuing hooks: assembled lines, idempotent allocation SQL, never-raise guarantees."""

from __future__ import annotations

import json

import pytest
from app.services.db import SqlResult
from app.services.invoicing import allocation, builder, issue
from app.services.invoicing.builder import InvoiceInputLine, build_invoice_payload

ORDER = "dddddddd-dddd-dddd-dddd-dddddddddddd"
CHECKOUT = "cccccccc-cccc-cccc-cccc-cccccccccccc"
PAYMENT = "pppppppp-pppp-pppp-pppp-pppppppppppp"


def _order_json(*, delivery: int = 0, coupon: int = 0) -> str:
    return json.dumps(
        {
            "items": [{"title": "Phone case", "qty": 2, "unit": 5000}],
            "delivery": delivery,
            "coupon": coupon,
        }
    )


def test_lines_total_matches_amount_paid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        issue,
        "run_sql_script",
        lambda _s: SqlResult(True, [_order_json(delivery=1500, coupon=200)]),
    )
    lines = issue.load_order_invoice_lines(ORDER)
    payload = build_invoice_payload(
        kind="invoice", series="INV-2026", invoice_no=1, order_id=ORDER, lines=lines
    )
    assert payload.total_ngwee == 2 * 5000 + 1500 - 200
    assert [line.description for line in lines][-1] == "Coupon discount"
    assert payload.lines[-1].line_total_ngwee == -200


def test_order_without_items_is_not_invoiced(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = json.dumps({"items": [], "delivery": 0, "coupon": 0})
    monkeypatch.setattr(issue, "run_sql_script", lambda _s: SqlResult(True, [empty]))
    with pytest.raises(ValueError):
        issue.load_order_invoice_lines(ORDER)


def test_missing_order_is_not_invoiced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(issue, "run_sql_script", lambda _s: SqlResult(True, []))
    with pytest.raises(LookupError):
        issue.load_order_invoice_lines(ORDER)


def test_hooks_never_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    boom = SqlResult(False, [], "db down")
    monkeypatch.setattr(issue, "run_sql_script", lambda _s: boom)
    issue.try_issue_tax_invoice(ORDER)  # must not raise
    issue.try_issue_receipts_for_checkout(payment_id=PAYMENT, checkout_group_id=CHECKOUT)


def test_receipt_hook_issues_one_per_order_and_survives_one_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    second = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
    monkeypatch.setattr(issue, "_checkout_order_ids", lambda _cg: [ORDER, second])
    seen: list[str] = []

    def fake_issue(order_id: str, *, payment_id: str) -> None:
        seen.append(order_id)
        if order_id == ORDER:
            raise RuntimeError("first fails")

    monkeypatch.setattr(issue, "issue_receipt_for_order", fake_issue)
    issue.try_issue_receipts_for_checkout(payment_id=PAYMENT, checkout_group_id=CHECKOUT)
    assert seen == [ORDER, second]


def test_allocation_is_locked_and_idempotent_per_order_and_series(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts: list[str] = []

    def fake(script: str) -> SqlResult:
        scripts.append(script)
        return SqlResult(True, ["BEGIN", "7", "COMMIT"])

    monkeypatch.setattr(allocation, "run_sql_script", fake)
    no = allocation.allocate_and_persist_invoice(
        series="RCP",
        invoice_id="11111111-1111-1111-1111-111111111111",
        order_id=ORDER,
        snapshot={"k": 1},
        vat_flag=False,
        vat_ngwee=0,
    )
    assert no == 7
    sql = scripts[0]
    assert "pg_advisory_xact_lock" in sql
    # The number is only consumed when no invoice exists for (order, series).
    assert "WHERE NOT EXISTS (SELECT 1 FROM existing)" in sql
    assert sql.index("pg_advisory_xact_lock") < sql.index("next_invoice_no")


def test_discount_line_is_negative_and_vat_off() -> None:
    payload = build_invoice_payload(
        kind="receipt",
        series="RCP",
        invoice_no=1,
        order_id=ORDER,
        lines=(
            InvoiceInputLine("Item", 1, 1000),
            InvoiceInputLine("Coupon discount", 1, 300, is_discount=True),
        ),
    )
    assert payload.total_ngwee == 700
    assert payload.vat_ngwee == 0
    assert builder.RECEIPT_SERIES == "RCT"


def test_admin_can_access_any_invoice_but_strangers_cannot() -> None:
    from app.errors import AppError
    from app.routers.invoices import authorize_invoice_access
    from tests.test_invoices import FakeSupabase, _seed

    fake = FakeSupabase()
    _seed(fake)
    service = type("S", (), {"client": fake})()
    stranger = "77777777-7777-7777-7777-777777777777"
    order = "dddddddd-dddd-dddd-dddd-dddddddddddd"

    assert (
        authorize_invoice_access(
            service, order_id=order, subject_id=stranger, roles=frozenset({"admin"})
        )
        == "admin"
    )
    with pytest.raises(AppError) as excinfo:
        authorize_invoice_access(
            service, order_id=order, subject_id=stranger, roles=frozenset({"customer"})
        )
    assert excinfo.value.http_status == 404
    with pytest.raises(AppError):
        authorize_invoice_access(service, order_id=order, subject_id=stranger)


def _text(pdf: bytes) -> bytes:
    """PDF string literals escape parentheses."""
    return pdf.replace(b"\\(", b"(").replace(b"\\)", b")")


def _assert_no_tax_invoice_claim(pdf: bytes) -> None:
    """Guard (ZRA, 9 Dec): the only 'tax invoice' wording allowed is the disclaimer."""
    import re

    text = _text(pdf).decode("latin-1")
    for allowed in (
        "Payment receipt (not a tax invoice)",
        "Credit note (not a tax credit note)",
        "This is not a tax invoice. The seller issues the tax invoice for this sale.",
        "VAT, if any, is shown on the seller's tax invoice",
    ):
        text = text.replace(allowed, "")
    assert not re.search(r"tax\s+invoice", text, re.I)
    assert not re.search(r"\(Invoice\)|\bInvoice\b", text)


def test_credit_note_title_is_not_a_tax_credit_note() -> None:
    from app.services.invoicing.pdf import render_invoice_pdf

    payload = build_invoice_payload(
        kind="invoice",
        series="CRN-2026",
        invoice_no=1,
        order_id=ORDER,
        lines=(InvoiceInputLine("Item", 1, 1000),),
    )
    pdf = render_invoice_pdf(payload.to_snapshot())
    assert b"Credit note (not a tax credit note)" in _text(pdf)
    _assert_no_tax_invoice_claim(pdf)


def test_series_is_prefix_plus_lusaka_year_and_titles_never_say_tax_invoice() -> None:
    from datetime import UTC, datetime

    from app.services.invoicing.builder import series_for
    from app.services.invoicing.pdf import invoice_filename, render_invoice_pdf

    # 23:30 UTC on 31 Dec is already 1 Jan in Lusaka (UTC+2).
    assert series_for("INV", datetime(2026, 12, 31, 23, 30, tzinfo=UTC)) == "INV-2027"
    assert series_for("RCT", datetime(2026, 6, 1, tzinfo=UTC)) == "RCT-2026"

    for series, title in (
        ("RCT-2026", b"Payment receipt (not a tax invoice)"),
        ("INV-2026", b"Payment receipt (not a tax invoice)"),
    ):
        payload = build_invoice_payload(
            kind="receipt" if series.startswith("RCT") else "invoice",
            series=series,
            invoice_no=1,
            order_id=ORDER,
            lines=(InvoiceInputLine("Item", 1, 1000),),
        )
        pdf = render_invoice_pdf(payload.to_snapshot())
        assert title in _text(pdf)
        _assert_no_tax_invoice_claim(pdf)
        name = invoice_filename(payload.to_snapshot())
        assert name == f"receipt-{series}-000001.pdf"
        assert b"seller issues the tax invoice" in pdf
        assert b"seller not VAT registered" not in pdf
    assert b"TPIN not yet provided" in pdf
    assert b"Sold via Convergeo" in pdf


def test_already_issued_check_matches_prefix_not_year(monkeypatch: pytest.MonkeyPatch) -> None:
    scripts: list[str] = []

    def fake_run(script: str) -> SqlResult:
        scripts.append(script)
        return SqlResult(True, ["3"])

    monkeypatch.setattr(allocation, "run_sql_script", fake_run)
    allocation.allocate_and_persist_invoice(
        series="RCT-2027",
        invoice_id="11111111-1111-1111-1111-111111111111",
        order_id=ORDER,
        snapshot={},
        vat_flag=False,
        vat_ngwee=0,
    )
    sql = scripts[0]
    assert "series LIKE 'RCT-%'" in sql  # a 31 Dec -> 1 Jan retry finds RCT-2026
    assert "':' || 'RCT'" in sql  # lock key has no year


def test_invoice_meta_makes_no_network_call(monkeypatch: pytest.MonkeyPatch) -> None:
    row = json.dumps({"order_ref": ORDER, "shop_name": "Shop", "cod": False, "payment_rail": "mtn"})
    monkeypatch.setattr(issue, "run_sql_script", lambda _s: SqlResult(True, [row]))
    assert not hasattr(issue, "httpx")  # nothing in the hook path can fetch a logo
    meta = issue.load_invoice_meta(ORDER)
    assert meta["seller"]["logo_png_b64"] is None
    assert meta["payment"]["rail"] == "mtn"
