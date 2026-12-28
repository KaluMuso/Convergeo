"""One integration test for the order email renderer (HTML + plain-text parity)."""

from __future__ import annotations

import html
import re
from typing import Any

import pytest
from app.services.notifications.adapters.email import render_email_html, render_email_plain_text

SITE = "https://vergeo5.com"
ORDER_URL = f"{SITE}/en/account/orders/o-delivered-1"
REPORT_URL = f"{ORDER_URL}#report-problem-heading"
RETURN_A = f"{ORDER_URL}/return?item=item-a"
RETURN_B = f"{ORDER_URL}/return?item=item-b"
RETURN_C = f"{ORDER_URL}/return?item=item-c"
SPECIAL_TITLE = 'Café & "Kettle" <2L>'
RETRY_URL = f"{SITE}/en/account/orders/o-pay-1/pay"


def _hrefs(html: str) -> list[str]:
    return re.findall(r'<a href="([^"]+)"', html)


def _without_ld_json(html: str) -> str:
    return re.sub(
        r'<script type="application/ld\+json">.*?</script>',
        "",
        html,
        flags=re.DOTALL,
    )


def _assert_count(haystack: str, needle: str, expected: int) -> None:
    assert haystack.count(needle) == expected, (
        f"expected {needle!r} x{expected}, got x{haystack.count(needle)}"
    )


def test_order_email_renderer_matches_buyer_facing_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Render real templates through the production email path (no outbound send)."""
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")

    delivered_payload: dict[str, Any] = {
        "order_id": "o-delivered-1",
        "order_reference": "DE1VERED",
        "fulfilment": "pickup",
        "report_deadline": "2026-12-27T21:30:59+00:00",
        "report_url": REPORT_URL,
        "return_items": [
            {"title": SPECIAL_TITLE, "url": RETURN_A, "qty": 2},
            {"title": "Steam iron", "url": RETURN_B, "qty": 1},
            {"title": "Ceramic mug", "url": RETURN_C, "qty": 3},
        ],
    }
    _, delivered_html, _, _ = render_email_html(
        "order_delivered_report",
        payload=delivered_payload,
    )
    delivered_text = render_email_plain_text("order_delivered_report", payload=delivered_payload)

    # 1) Every returnable line is listed once with the right product name.
    return_titles = (SPECIAL_TITLE, "Steam iron", "Ceramic mug")
    for title in return_titles:
        label = f"Request a return: {title}"
        _assert_count(delivered_html, html.escape(label), 1)
        _assert_count(delivered_text, label, 1)
    _assert_count(delivered_html, RETURN_A, 1)
    _assert_count(delivered_html, RETURN_B, 1)
    _assert_count(delivered_html, RETURN_C, 1)
    # Qty on return_items is ignored by the template (see PR note).

    # 2) Special characters: escaped in HTML, readable in plain text.
    assert "&lt;2L&gt;" in delivered_html
    assert "&amp;" in delivered_html and "&quot;Kettle&quot;" in delivered_html
    assert "<2L>" not in delivered_html.split("<script")[0]
    assert SPECIAL_TITLE in delivered_text
    assert "&lt;" not in delivered_text and "&quot;" not in delivered_text

    # 3) Pickup orders use collection wording, not delivery phrasing.
    assert "was collected" in delivered_html and "was collected" in delivered_text
    assert "Delivery address" not in delivered_html and "delivery" not in delivered_html.lower()
    pickup_rich: dict[str, Any] = {
        "order_reference": "PICKUP01",
        "order_url": ORDER_URL,
        "track_url": ORDER_URL,
        "fulfilment": "pickup",
        "items": [{"title": "Canvas tote", "qty": 1, "unit_price_ngwee": 4_500}],
    }
    _, pickup_html, _, _ = render_email_html("order_ready_pickup", payload=pickup_rich)
    pickup_text = render_email_plain_text("order_ready_pickup", payload=pickup_rich)
    pickup_visible = _without_ld_json(pickup_html)
    assert "Ready for pickup" in pickup_visible
    assert "ready for pickup" in pickup_text.lower()
    assert "delivery" not in pickup_visible.lower() and "delivery" not in pickup_text.lower()
    assert "On its way" not in pickup_visible and "On its way" not in pickup_text

    # 4) Failed-payment retry link only when the payload carries retry_url.
    failed_with_link = {"amount_ngwee": 12_500, "retry_url": RETRY_URL}
    _, failed_html, _, _ = render_email_html("payment_failed", payload=failed_with_link)
    failed_text = render_email_plain_text("payment_failed", payload=failed_with_link)
    assert f'<a href="{RETRY_URL}">Open your orders to try again</a>' in failed_html
    assert RETRY_URL in failed_text

    failed_without_url = {"amount_ngwee": 12_500}
    _, failed_plain_html, _, _ = render_email_html("payment_failed", payload=failed_without_url)
    assert "<a href=" not in failed_plain_html
    _, ok_html, _, _ = render_email_html(
        "payment_received",
        payload={"order_reference": "PAID0001", "amount_ngwee": 12_500},
    )
    assert "try again" not in ok_html.lower()

    # 5) Plain text carries the same facts and links as HTML for the delivered report.
    delivered_links = _hrefs(delivered_html)
    for url in delivered_links:
        assert url in delivered_text, f"missing link in plain text: {url}"
    assert "by Sunday 27 December 2026, 23:30 (Lusaka time)" in delivered_html
    assert "by Sunday 27 December 2026, 23:30 (Lusaka time)" in delivered_text
    assert "report a problem" in delivered_html.lower()
    assert REPORT_URL in delivered_text