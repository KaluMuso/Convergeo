"""Every email goes out under a fixed, filterable sender and subject prefix (King, 28 Nov 2026)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from app.services.notifications.adapters.base import OutboxMessage
from app.services.notifications.adapters.email import (
    EMAIL_TEMPLATES,
    TEMPLATE_STREAMS,
    ResendEmailAdapter,
    UnknownEmailTemplateError,
    email_stream_for,
    render_email_html,
)

EXPECTED = {
    "order_confirmed": ("Convergeo Orders <orders@vergeo5.com>", "[Convergeo Order] "),
    "vendor_new_order": ("Convergeo Orders <orders@vergeo5.com>", "[Convergeo Order] "),
    "ticket_issued": ("Convergeo Orders <orders@vergeo5.com>", "[Convergeo Order] "),
    "payment_receipt": ("Convergeo Payments <payments@vergeo5.com>", "[Convergeo Payment] "),
    "payment_failed": ("Convergeo Payments <payments@vergeo5.com>", "[Convergeo Payment] "),
    "payout_sent": ("Convergeo Payments <payments@vergeo5.com>", "[Convergeo Payment] "),
    "payout_failed": ("Convergeo Payments <payments@vergeo5.com>", "[Convergeo Payment] "),
    "kyc_approved": ("Convergeo Vendors <vendors@vergeo5.com>", "[Convergeo Vendor] "),
    "kyc_rejected": ("Convergeo Vendors <vendors@vergeo5.com>", "[Convergeo Vendor] "),
    "business_verified": ("Convergeo Vendors <vendors@vergeo5.com>", "[Convergeo Vendor] "),
}


def test_every_template_has_an_explicit_stream() -> None:
    assert set(TEMPLATE_STREAMS) == set(EMAIL_TEMPLATES)


def test_unknown_or_missing_template_is_never_rendered_as_a_receipt() -> None:
    for name in ("no_such_template", None, ""):
        with pytest.raises(UnknownEmailTemplateError):
            render_email_html(name, payload={"order_id": "x"})


@pytest.mark.parametrize("template", sorted(EMAIL_TEMPLATES))
def test_subject_starts_with_stream_prefix_once(template: str) -> None:
    subject, _, _, _ = render_email_html(template, payload={"order_id": "ord-1"})
    prefix = TEMPLATE_STREAMS[template].subject_prefix
    assert subject.startswith(prefix + " ")
    assert subject.count("[Convergeo") == 1
    assert "Vergeo5" not in subject


@pytest.mark.asyncio
@pytest.mark.parametrize(("template", "expected"), sorted(EXPECTED.items()))
async def test_resend_payload_uses_stream_sender_and_support_reply_to(
    template: str, expected: tuple[str, str]
) -> None:
    sender, prefix = expected
    bodies: list[dict[str, Any]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "email-1"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = ResendEmailAdapter(api_key="re_test", client=client)
    message = OutboxMessage(
        id=f"msg-{template}",
        dedupe_key=f"{template}:email",
        channel="email",
        template=template,
        payload={"email": "buyer@example.com", "order_id": "ord-7"},
    )
    assert (await adapter.send(message)).success is True
    body = bodies[0]
    assert body["from"] == sender
    assert body["reply_to"] == "support@vergeo5.com"
    assert body["subject"].startswith(prefix)


def test_from_env_reads_domain_and_reply_to(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("RESEND_SENDER_DOMAIN", "mail.vergeo5.com")
    monkeypatch.setenv("RESEND_REPLY_TO", "help@vergeo5.com")
    adapter = ResendEmailAdapter.from_env()
    assert adapter.sender_domain == "mail.vergeo5.com"
    assert adapter.reply_to == "help@vergeo5.com"
    assert email_stream_for("payout_sent").sender(adapter.sender_domain) == (
        "Convergeo Payments <payments@mail.vergeo5.com>"
    )


def test_from_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("RESEND_SENDER_DOMAIN", "")
    monkeypatch.delenv("RESEND_REPLY_TO", raising=False)
    adapter = ResendEmailAdapter.from_env()
    assert adapter.sender_domain == "vergeo5.com"
    assert adapter.reply_to == "support@vergeo5.com"


def test_vendor_weekly_digest_email_renders_real_digest_not_a_receipt() -> None:
    from app.services.notifications.adapters.email import render_email_html

    subject, body, _, _ = render_email_html(
        "vendor_weekly_digest",
        payload={
            "shop_name": "Kabwe <Phones>",
            "orders": 12,
            "sales_ngwee": 348000,
            "top_item": "Samsung A15 case",
            "new_followers": 4,
            "pending_actions": 1,
            "next_payout_ngwee": 290000,
        },
    )
    assert subject.startswith("[Convergeo Vendor] ")
    assert "12 orders" in subject and "K3480.00" in subject
    assert "Kabwe &lt;Phones&gt;" in body
    assert "K2900.00" in body and "receipt" not in body.lower()


@pytest.mark.asyncio
async def test_unknown_email_template_fails_permanently_instead_of_sending_a_receipt() -> None:
    import httpx
    from app.services.notifications.adapters.base import FailureKind, OutboxMessage
    from app.services.notifications.adapters.email import ResendEmailAdapter

    calls: list[int] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"id": "x"})

    adapter = ResendEmailAdapter(
        api_key="re_test", client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    result = await adapter.send(
        OutboxMessage(
            id="m1",
            dedupe_key="abandoned_cart:c1:email",
            channel="email",
            template="price_drop_alert",
            payload={"email": "a@example.com"},
        )
    )
    assert result.success is False and result.failure_kind is FailureKind.PERMANENT
    assert calls == []


def test_processing_status_renders_the_packed_email(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORDER_EMAILS_V2", "true")
    subject, html_body, _, body_key = render_email_html(
        "order_status_changed",
        payload={"order_reference": "ABCD1234", "to_status": "processing"},
    )
    assert subject.startswith("[Convergeo Order]")
    assert "is being packed" in subject
    assert "ABCD1234" in subject
    assert "being packed" in html_body
    assert body_key == "notifications.email.order_packed.body"


def test_other_statuses_keep_the_generic_status_email() -> None:
    _, html_body, _, body_key = render_email_html(
        "order_status_changed",
        payload={"order_reference": "ABCD1234", "to_status": "shipped"},
    )
    assert "on its way" in html_body
    assert body_key == "notifications.email.order_status_changed.body"


def test_packed_email_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ORDER_EMAILS_V2", raising=False)
    _, _, _, body_key = render_email_html(
        "order_status_changed",
        payload={"order_reference": "ABCD1234", "to_status": "processing"},
    )
    assert body_key == "notifications.email.order_status_changed.body"
