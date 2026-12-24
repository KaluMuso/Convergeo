"""AliExpress-style rich order status emails (B2)."""

from __future__ import annotations

import re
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


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")


@pytest.mark.parametrize("template", sorted(RICH_ORDER_EMAIL_TEMPLATES))
def test_rich_layout_when_items_present(template: str) -> None:
    subject, html_body, _, _ = render_email_html(template, payload={**RICH_PAYLOAD})
    assert subject.startswith("[Convergeo ")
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
    assert "Convergeo · shop at vergeo5.com" in html_body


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


def test_markup_is_in_the_rich_html_but_not_the_plain_text() -> None:
    _, html_body, _, _ = render_email_html("order_shipped", payload=RICH_PAYLOAD)
    assert html_body.count("application/ld+json") == 1
    text = render_email_plain_text("order_shipped", payload=RICH_PAYLOAD)
    assert "schema.org" not in text and "@type" not in text


def test_shipped_keeps_tracking_info_and_no_false_total() -> None:
    payload = {k: v for k, v in RICH_PAYLOAD.items() if k != "amount_ngwee"}
    payload["tracking_info"] = "Rider: Banda"
    _, html_body, _, _ = render_email_html("order_shipped", payload=payload)
    text = render_email_plain_text("order_shipped", payload=payload)
    for out in (html_body, text):
        assert "Rider: Banda" in out
        assert "Order total" not in out and "K0.00" not in out


def test_processing_status_uses_packed_copy_in_both_parts() -> None:
    payload = {**RICH_PAYLOAD, "to_status": "processing"}
    _, html_body, _, _ = render_email_html("order_status_changed", payload=payload)
    text = render_email_plain_text("order_status_changed", payload=payload)
    assert "Being packed" in html_body and "Being packed" in text


@pytest.mark.parametrize("locale", ["bem", "nya"])
def test_other_locales_get_english_without_draft_markers(locale: str) -> None:
    _, html_body, _, _ = render_email_html("order_confirmed", locale=locale, payload=RICH_PAYLOAD)
    assert "warning" not in html_body and "Order confirmed" in html_body


@pytest.mark.parametrize("flag", [None, "false", "1"])
def test_old_layout_unless_flag_is_true(monkeypatch: pytest.MonkeyPatch, flag: str | None) -> None:
    if flag is None:
        monkeypatch.delenv("ORDER_EMAILS_V2", raising=False)
    else:
        monkeypatch.setenv("ORDER_EMAILS_V2", flag)
    _, html_body, _, _ = render_email_html("order_confirmed", payload=RICH_PAYLOAD)
    assert "Your order is confirmed." in html_body
    assert "Samsung A15 case" not in html_body and "ld+json" not in html_body


def test_money_uses_ngwee_major_strings_only() -> None:
    html = build_rich_order_email_html(
        "order_receipt",
        order_id="R1",
        amount_major="250.00",
        payload=RICH_PAYLOAD,
    )
    assert "K250.00" in html
    assert re.search(r"K250(?:\.0)?(?:[^0-9]|$)", html)


@pytest.mark.parametrize("template", sorted(RICH_ORDER_EMAIL_TEMPLATES - {"payment_received"}))
def test_no_money_held_claim_for_orders_that_may_be_unpaid(template: str) -> None:
    _, html_body, _, _ = render_email_html(template, payload=RICH_PAYLOAD)
    text = render_email_plain_text(template, payload=RICH_PAYLOAD)
    assert "held" not in html_body and "held" not in text


@pytest.mark.parametrize("template", ["order_confirmed", "order_delivered"])
def test_pickup_orders_show_no_delivery_address(template: str) -> None:
    payload = {**RICH_PAYLOAD, "fulfilment": "pickup", "address_label": "Pickup from the shop"}
    _, html_body, _, _ = render_email_html(template, payload=payload)
    text = render_email_plain_text(template, payload=payload)
    for out in (html_body, text):
        assert "Delivery address" not in out and "Pickup from the shop" not in out
    assert "OnSitePickup" in html_body and "streetAddress" not in html_body


def test_one_button_when_track_and_view_are_the_same_page() -> None:
    payload = {**RICH_PAYLOAD, "order_url": RICH_PAYLOAD["track_url"]}
    _, html_body, _, _ = render_email_html("order_shipped", payload=payload)
    assert "Track order" in html_body and "View order" not in html_body
    assert "View order" not in render_email_plain_text("order_shipped", payload=payload)


def test_fallback_text_keeps_recommendation_links_on_their_own_lines() -> None:
    picks = [
        {"title": f"R{i}", "price_ngwee": 100, "item_url": f"https://vergeo5.com/en/p/r{i}"}
        for i in range(4)
    ]
    text = render_email_plain_text("order_confirmed", payload={"recommendations": picks})
    lines = text.splitlines()
    for i in range(4):
        assert any(f"R{i} (https://vergeo5.com/en/p/r{i}) K1.00" in line for line in lines)
        assert sum(f"/en/p/r{i}" in line for line in lines) == 1
