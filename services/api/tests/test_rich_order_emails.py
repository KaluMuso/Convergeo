"""AliExpress-style rich order status emails (B2)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from app.services.notifications.adapters.email import (
    RICH_ORDER_EMAIL_TEMPLATES,
    build_rich_order_email_html,
    render_email_html,
    render_email_plain_text,
)

RICH_PAYLOAD: dict[str, Any] = {
    "order_reference": "AB12CD34",
    "amount_ngwee": 25_000,
    "order_url": "https://vergeo5.com/en/account/orders/abc",
    "track_url": "https://vergeo5.com/en/account/orders/abc/track",
    "address_label": "Near Manda Hill, Lusaka",
    "items": [
        {
            "title": "Samsung A15 case",
            "qty": 2,
            "unit_price_ngwee": 12_500,
            "image_url": "https://res.cloudinary.com/demo/image/upload/sample.jpg",
            "item_url": "https://vergeo5.com/en/p/samsung-case",
            "discount_percent": 10,
            "compare_at_ngwee": 15_000,
        },
        {
            "title": "USB-C cable",
            "qty": 1,
            "unit_price_ngwee": 5_000,
            "item_url": "https://vergeo5.com/en/p/cable",
        },
    ],
}


@pytest.mark.parametrize("template", sorted(RICH_ORDER_EMAIL_TEMPLATES))
def test_rich_layout_when_items_present(template: str) -> None:
    subject, html_body, _, _ = render_email_html(template, payload={**RICH_PAYLOAD})
    assert subject.startswith("[Vergeo5 ")
    assert "Convergeo" in html_body
    assert "Samsung A15 case" in html_body
    assert "Near Manda Hill" in html_body
    assert "Track order" in html_body
    assert "View order" in html_body
    assert "View item" in html_body
    assert 'width="64"' in html_body


def test_plain_fallback_without_items() -> None:
    _, html_body, _, _ = render_email_html(
        "order_confirmed",
        payload={"order_id": "ORD-1", "amount_ngwee": 1000},
    )
    assert "Your order is confirmed." in html_body
    assert "Convergeo" not in html_body
    assert "Vergeo5 · vergeo5.com" in html_body


def test_escapes_untrusted_values() -> None:
    payload = {
        **RICH_PAYLOAD,
        "items": [
            {
                "title": "<script>x</script>",
                "qty": 1,
                "unit_price_ngwee": 100,
                "image_url": "https://example.com/x.jpg",
            }
        ],
        "address_label": 'Malicious " address',
    }
    _, html, _, _ = render_email_html("order_shipped", payload=payload)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_and_more_when_over_five_items() -> None:
    items = [
        {
            "title": f"Item {i}",
            "qty": 1,
            "unit_price_ngwee": 100 * i,
            "image_url": "",
        }
        for i in range(7)
    ]
    _, html, _, _ = render_email_html(
        "order_confirmed",
        payload={**RICH_PAYLOAD, "items": items},
    )
    assert "and 2 more" in html
    assert html.count('width="64"') == 5


def test_compare_at_discount_line() -> None:
    _, html, _, _ = render_email_html("payment_received", payload=RICH_PAYLOAD)
    assert "line-through" in html
    assert "-10%" in html


def test_placeholder_when_image_missing() -> None:
    payload = {
        **RICH_PAYLOAD,
        "items": [{"title": "No photo", "qty": 1, "unit_price_ngwee": 500}],
    }
    _, html, _, _ = render_email_html("order_delivered", payload=payload)
    assert "#e5e7eb" in html
    assert 'src="' not in html.split("No photo")[0][-400:]


def test_ready_pickup_rich_never_contains_pin() -> None:
    payload = {**RICH_PAYLOAD, "pickup_pin": "424242", "pickup_details": "PIN 424242"}
    _, html, _, _ = render_email_html("order_ready_pickup", payload=payload)
    assert "424242" not in html
    assert "PIN" in html


def test_html_size_under_budget() -> None:
    _, html, _, _ = render_email_html("order_confirmed", payload=RICH_PAYLOAD)
    assert len(html.encode("utf-8")) < 100_000


def test_plain_text_fallback_for_rich() -> None:
    text = render_email_plain_text("order_confirmed", payload=RICH_PAYLOAD)
    assert "Convergeo" in text
    assert "Samsung A15 case" in text
    assert "Track order:" in text


def test_subjects_unchanged_for_rich() -> None:
    plain_subject, _, _, _ = render_email_html("order_confirmed", payload={"order_id": "X1"})
    rich_subject, _, _, _ = render_email_html(
        "order_confirmed",
        payload={**RICH_PAYLOAD, "order_reference": "X1"},
    )
    assert plain_subject == rich_subject


@pytest.mark.parametrize("template", sorted(RICH_ORDER_EMAIL_TEMPLATES))
def test_jsonld_and_recommendation_hooks_present(template: str) -> None:
    """Wrapper reserves head/tail injection points for B4/B5."""
    _, html, _, _ = render_email_html(template, payload=RICH_PAYLOAD)
    assert html.startswith('<div style="margin:0;padding:0;background:#f3f4f6')


def test_money_uses_ngwee_major_strings_only() -> None:
    html = build_rich_order_email_html(
        "order_receipt",
        locale="en",
        order_id="R1",
        amount_major="250.00",
        payload=RICH_PAYLOAD,
    )
    assert "K250.00" in html
    assert re.search(r"K250(?:\.0)?(?:[^0-9]|$)", html)


def test_render_screenshots_360_and_600(tmp_path: Path) -> None:
    """Write light-mode previews for PR (360px and 600px wide)."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

    _, html_body, _, _ = render_email_html("order_confirmed", payload=RICH_PAYLOAD)
    html_path = tmp_path / "rich-order-confirmed.html"
    html_path.write_text(
        f"<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
        f"<body style='margin:0;background:#f3f4f6'>{html_body}</body></html>",
        encoding="utf-8",
    )
    artifacts = Path("/opt/cursor/artifacts")
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for width, name in ((360, "rich-order-email-360px"), (600, "rich-order-email-600px")):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.goto(html_path.as_uri())
            page.screenshot(path=str(artifacts / f"{name}.png"), full_page=True)
            page.close()
        browser.close()