"""Rich layout for order_receipt only (split from held B2 set)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from app.services.notifications.adapters.email import (
    build_rich_order_receipt_email_html,
    render_email_html,
    render_email_plain_text,
)

RICH_PAYLOAD: dict[str, Any] = {
    "order_reference": "AB12CD34",
    "amount_ngwee": 25_000,
    "receipt_series": "RCT-2026",
    "receipt_invoice_no": 7,
    "seller_tpin": "1002003004",
    "order_url": "https://vergeo5.com/en/account/orders/abc",
    "address_label": "Near Manda Hill, Lusaka",
    "items": [
        {
            "title": "Samsung A15 case",
            "qty": 2,
            "unit_price_ngwee": 12_500,
            "image_url": "https://res.cloudinary.com/demo/image/upload/sample.jpg",
        },
        {
            "title": "USB-C cable",
            "qty": 1,
            "unit_price_ngwee": 5_000,
        },
    ],
}


def test_rich_receipt_when_items_present() -> None:
    subject, html_body, _, _ = render_email_html("order_receipt", payload={**RICH_PAYLOAD})
    assert subject.startswith("[Convergeo Order]")
    assert "Convergeo" in html_body
    assert "Payment receipt (not a tax invoice)" in html_body
    assert "RCT-2026-000007" in html_body
    assert "Seller TPIN:" in html_body
    assert "1002003004" in html_body
    assert "Tax invoice" not in html_body
    assert "Samsung A15 case" in html_body
    assert "Near Manda Hill" in html_body
    assert "View order" in html_body
    assert "Track order" not in html_body
    assert 'width="64"' in html_body


def test_plain_fallback_without_items() -> None:
    _, html_body, _, _ = render_email_html(
        "order_receipt",
        payload={"order_id": "ORD-1", "amount_ngwee": 1000},
    )
    assert "Thank you for your order." in html_body
    assert "Order receipt" not in html_body
    assert 'width="64"' not in html_body
    assert "Convergeo · shop at vergeo5.com" in html_body


def test_plain_receipt_meta_when_number_present() -> None:
    _, html_body, _, _ = render_email_html(
        "order_receipt",
        payload={
            "order_id": "ORD-2",
            "amount_ngwee": 500,
            "receipt_number": "INV-2026-000042",
            "seller_tpin": "999",
        },
    )
    assert "Payment receipt (not a tax invoice)" in html_body
    assert "INV-2026-000042" in html_body
    assert "Seller TPIN: 999" in html_body
    assert 'width="64"' not in html_body


def test_other_templates_stay_plain() -> None:
    _, html_body, _, _ = render_email_html(
        "order_confirmed",
        payload={**RICH_PAYLOAD},
    )
    assert "Your order is confirmed." in html_body
    assert "Order receipt" not in html_body
    assert 'width="64"' not in html_body


def test_rejects_unsafe_image_and_order_urls() -> None:
    payload = {
        **RICH_PAYLOAD,
        "order_url": "javascript:alert(1)",
        "items": [
            {
                "title": "Gadget",
                "qty": 1,
                "unit_price_ngwee": 100,
                "image_url": "data:text/html,<script>alert(1)</script>",
            }
        ],
    }
    _, html, _, _ = render_email_html("order_receipt", payload=payload)
    assert "javascript:" not in html
    assert "data:" not in html
    assert "View order" not in html
    assert "<img" not in html


def test_https_order_url_on_unlisted_host_drops_button() -> None:
    _, html, _, _ = render_email_html(
        "order_receipt",
        payload={**RICH_PAYLOAD, "order_url": "https://evil.example/steal"},
    )
    assert "View order" not in html
    assert "evil.example" not in html


def test_omits_line_price_when_ngwee_missing() -> None:
    payload = {
        **RICH_PAYLOAD,
        "items": [{"title": "Gift wrap", "qty": 1}],
    }
    _, html, _, _ = render_email_html("order_receipt", payload=payload)
    assert "Gift wrap" in html
    assert "K0.00" not in html
    plain = render_email_plain_text("order_receipt", payload=payload)
    assert "K0.00" not in plain


def test_plain_fallback_when_any_shown_item_lacks_title() -> None:
    _, html, _, _ = render_email_html(
        "order_receipt",
        payload={
            **RICH_PAYLOAD,
            "items": [
                {"title": "OK", "qty": 1, "unit_price_ngwee": 100},
                {"title": "", "qty": 1, "unit_price_ngwee": 200},
            ],
        },
    )
    assert "Thank you for your order." in html
    assert "Samsung A15 case" not in html


def test_escapes_untrusted_values() -> None:
    payload = {
        **RICH_PAYLOAD,
        "items": [
            {
                "title": "<script>x</script>",
                "qty": 1,
                "unit_price_ngwee": 100,
            }
        ],
        "address_label": 'Evil " address',
        "seller_tpin": "<img>",
    }
    _, html, _, _ = render_email_html("order_receipt", payload=payload)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_and_more_when_over_five_items() -> None:
    items = [
        {"title": f"Item {i}", "qty": 1, "unit_price_ngwee": 100 * i}
        for i in range(7)
    ]
    _, html, _, _ = render_email_html(
        "order_receipt",
        payload={**RICH_PAYLOAD, "items": items},
    )
    assert "and 2 more" in html
    assert html.count('width="64"') == 5


def test_money_uses_ngwee_major_strings_only() -> None:
    html = build_rich_order_receipt_email_html(
        locale="en",
        order_id="R1",
        amount_major="250.00",
        payload=RICH_PAYLOAD,
    )
    assert "K250.00" in html
    assert "K125.00" in html
    assert re.search(r"K\d+\.\d{2}", html)


def test_html_size_under_budget() -> None:
    _, html, _, _ = render_email_html("order_receipt", payload=RICH_PAYLOAD)
    assert len(html.encode("utf-8")) < 100_000


def test_plain_text_fallback_for_rich() -> None:
    text = render_email_plain_text("order_receipt", payload=RICH_PAYLOAD)
    assert "Convergeo" in text
    assert "Samsung A15 case" in text
    assert "View order:" in text
    assert "Payment receipt (not a tax invoice)" in text


def test_subjects_unchanged_for_rich() -> None:
    plain_subject, _, _, _ = render_email_html(
        "order_receipt",
        payload={"order_id": "X1", "amount_ngwee": 1},
    )
    rich_subject, _, _, _ = render_email_html(
        "order_receipt",
        payload={**RICH_PAYLOAD, "order_reference": "X1"},
    )
    assert plain_subject == rich_subject


def test_render_screenshots_360_and_600(tmp_path: Path) -> None:
    """Light-mode previews for PR (360px and 600px wide)."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    _, html_body, _, _ = render_email_html("order_receipt", payload=RICH_PAYLOAD)
    html_path = tmp_path / "rich-order-receipt.html"
    html_path.write_text(
        f"<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
        f"<body style='margin:0;background:#f3f4f6'>{html_body}</body></html>",
        encoding="utf-8",
    )
    shot_dir = tmp_path / "screenshots"
    shot_dir.mkdir()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, name in ((360, "order-receipt-email-360px"), (600, "order-receipt-email-600px")):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.goto(html_path.as_uri())
            out = shot_dir / f"{name}.png"
            page.screenshot(path=str(out), full_page=True)
            assert out.stat().st_size > 0
            page.close()
        browser.close()
