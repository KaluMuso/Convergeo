"""Task 37: cancelled-order channels use safer default copy; explicit refund text is preserved."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.notifications import web_push as wp
from app.services.notifications.adapters.email import render_email_html
from app.services.notifications.order_cancelled_copy import ORDER_CANCELLED_PAYMENT_NEXT_STEP
from app.services.notifications.templates.sms import render_sms_body

_REFUND_PROMISE_MARKERS = ("refund", "refunded", "rembours", "退还")
_LOCALES = ("en", "fr", "zh", "bem", "nya")

PAYLOAD: dict[str, Any] = {
    "order_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "order_reference": "AB12CD34",
}

_ORDER_MESSAGE_HELP_SLUGS = (
    "tracking-your-order",
    "how-escrow-works",
    "is-my-money-safe",
    "change-or-cancel-an-order",
    "pickup-with-qr-and-pin",
)


def _assert_no_refund_promise(text: str) -> None:
    lower = text.lower()
    for marker in _REFUND_PROMISE_MARKERS:
        assert marker not in lower, f"unexpected refund promise marker {marker!r} in {text!r}"


def test_cancelled_email_default_has_no_refund_promise() -> None:
    _, html_body, _, _ = render_email_html("order_cancelled", payload=dict(PAYLOAD))
    _assert_no_refund_promise(html_body)
    assert ORDER_CANCELLED_PAYMENT_NEXT_STEP in html_body


def test_cancelled_email_keeps_explicit_refund_detail() -> None:
    custom = "Your refund has been queued for review; no payout has been sent yet."
    _, html_body, _, _ = render_email_html(
        "order_cancelled",
        payload={**PAYLOAD, "refund_detail": custom},
    )
    assert custom in html_body
    assert ORDER_CANCELLED_PAYMENT_NEXT_STEP not in html_body


def test_cancelled_sms_default_has_no_refund_promise() -> None:
    body = render_sms_body("order_cancelled", PAYLOAD)
    assert body is not None
    _assert_no_refund_promise(body)
    assert ORDER_CANCELLED_PAYMENT_NEXT_STEP in body


def test_cancelled_sms_keeps_explicit_refund_detail() -> None:
    custom = "Your refund is being processed."
    body = render_sms_body("order_cancelled", {**PAYLOAD, "refund_detail": custom})
    assert body is not None
    assert custom in body


def _notifications_path(locale: str) -> Path:
    return _repo_root() / "packages/i18n/messages" / locale / "notifications.json"


def _customer_cancelled_notification() -> dict[str, Any]:
    return {
        "id": "n-1",
        "audience": "customer",
        "i18n_key": "notifications.inApp.customer.order_cancelled",
        "params": {"ref": PAYLOAD["order_reference"]},
        "link_path": "/account/orders/x",
    }


@pytest.mark.parametrize("locale", _LOCALES)
def test_cancelled_sms_catalog_default_has_no_refund_promise(locale: str) -> None:
    data = json.loads(_notifications_path(locale).read_text("utf-8"))
    template = data["sms"]["order_cancelled"]["body"]
    body = template.format(order_reference=PAYLOAD["order_reference"])
    _assert_no_refund_promise(body)


@pytest.mark.parametrize("locale", _LOCALES)
def test_cancelled_in_app_catalog_default_has_no_refund_promise(locale: str) -> None:
    data = json.loads(_notifications_path(locale).read_text("utf-8"))
    body = data["inApp"]["customer"]["order_cancelled"].format(ref=PAYLOAD["order_reference"])
    _assert_no_refund_promise(body)


@pytest.mark.parametrize("locale", _LOCALES)
def test_cancelled_push_default_has_no_refund_promise(locale: str) -> None:
    payload = wp.build_payload(_customer_cancelled_notification(), locale=locale, badge=None)
    _assert_no_refund_promise(payload["body"])


def test_cancelled_push_english_uses_safer_line() -> None:
    payload = wp.build_payload(_customer_cancelled_notification(), locale="en", badge=None)
    assert ORDER_CANCELLED_PAYMENT_NEXT_STEP in payload["body"]


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def test_help_center_support_email_constant() -> None:
    repo = _repo_root()
    marketing = (repo / "packages/i18n/messages/en/marketing.json").read_text("utf-8")
    common = (repo / "packages/i18n/messages/en/common.json").read_text("utf-8")
    assert "orderMessageSupport" in marketing
    assert "support@vergeo5.com" in common


def test_help_articles_about_order_messages_flag_order_messages() -> None:
    repo = _repo_root()
    help_dir = repo / "apps/customer/content/help"
    for slug in _ORDER_MESSAGE_HELP_SLUGS:
        raw = (help_dir / f"{slug}.mdx").read_text("utf-8")
        frontmatter = raw.split("---", 2)[1]
        assert "orderMessages: true" in frontmatter, slug