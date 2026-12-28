"""What buyers and shops read in email and in-app notices (checked 26 Dec 2026)."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.notifications.adapters.email import render_email_html, render_email_plain_text
from app.services.notifications.inventory import in_app_spec

ORDER_ID = "2d9521a0-6c1e-4f0b-9a57-2f0f6c3b9e11"
BUYER = "11111111-1111-4111-8111-111111111111"
SELLER = "22222222-2222-4222-8222-222222222222"


def _email(template: str, payload: dict[str, Any]) -> tuple[str, str]:
    subject, html_body, _, _ = render_email_html(template, payload=payload)
    return subject, html_body


@pytest.mark.parametrize("template", ["order_status_changed", "order_refund_required"])
def test_order_number_is_the_short_one_never_the_full_id(template: str) -> None:
    subject, body = _email(template, {"order_id": ORDER_ID, "to_status": "processing"})
    assert "2D9521A0" in subject and "2D9521A0" in body
    assert ORDER_ID not in subject + body


def test_payment_received_does_not_call_the_payment_reference_an_order() -> None:
    subject, body = _email(
        "payment_received", {"order_reference": "pay-abc123", "amount_ngwee": 25000}
    )
    assert subject.endswith("Convergeo received your payment of K250.00")
    assert "Payment reference:</strong> pay-abc123" in body
    assert "order pay-abc123" not in subject + body


def test_reply_wording_follows_who_is_reading() -> None:
    thread = {"customer_id": BUYER, "thread_id": "t"}
    _, to_buyer = _email("rfq_reply", {**thread, "recipient_id": BUYER})
    _, to_shop = _email("rfq_reply", {**thread, "recipient_id": SELLER})
    assert "A provider replied to your request" in to_buyer
    assert "A customer replied" in to_shop and "vendor app" in to_shop
    assert "A provider replied" not in to_shop


def test_shop_is_told_to_answer_a_product_question() -> None:
    _, body = _email("product_question_asked", {"vendor_id": SELLER})
    assert "Product Q&amp;A to answer it" in body
    assert "do not need to do anything" not in body


def test_id_check_rejection_points_at_the_screen_that_shows_why() -> None:
    _, body = _email("kyc_rejected", {"reason_template": "blurry_photo"})
    assert "Fix your ID verification" in body
    assert "Please review your submission" not in body


def test_failed_payment_links_to_orders() -> None:
    url = "https://vergeo5.com/en/account/orders"
    payload = {"amount_ngwee": 1000, "retry_url": url}
    _, body = _email("payment_failed", payload)
    assert f'<a href="{url}">Open your orders to try again</a>' in body
    assert url in render_email_plain_text("payment_failed", payload=payload)


def test_payout_hold_shows_lusaka_date_and_time() -> None:
    # 23:30 UTC on the 6th is already the 7th in Lusaka.
    _, body = _email("payout_method_changed", {"payout_hold_until": "2026-12-06T23:30:00+00:00"})
    assert "07 Dec 2026, 01:30 Lusaka time" in body


@pytest.mark.parametrize(
    ("template", "payload", "audience", "link"),
    [
        ("review_received", {}, "vendor", "/reviews"),
        ("return-vendor-action-required", {}, "vendor", "/returns"),
        ("low_stock_alert", {}, "vendor", "/listings"),
        ("payout_held", {}, "vendor", "/payouts"),
        ("rfq_expired", {}, "customer", "/account/jobs"),
        ("rfq_reply", {"customer_id": BUYER}, "customer", "/account/quotes"),
        ("rfq_reply", {"customer_id": SELLER}, "vendor", "/rfq"),
    ],
)
def test_in_app_notice_opens_a_page(
    template: str, payload: dict[str, Any], audience: str, link: str
) -> None:
    spec = in_app_spec(template, payload, BUYER)
    assert spec is not None
    assert (spec["audience"], spec["link_path"]) == (audience, link)


def test_accepted_quote_does_not_claim_the_deposit_is_already_held() -> None:
    _, body = _email("service_quote_accepted", {"deposit_ngwee": 5000, "total_job_ngwee": 20000})
    assert "still has to pay the deposit" in body
    assert "held safely" not in body and "secured" not in body
