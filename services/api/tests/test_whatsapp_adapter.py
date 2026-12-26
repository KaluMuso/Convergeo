"""Tests for WhatsApp Cloud API adapter and template registry."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from app.services.notifications.adapters.base import FailureKind, OutboxMessage
from app.services.notifications.adapters.whatsapp import (
    WhatsAppAdapter,
    classify_whatsapp_error,
)
from app.services.notifications.templates.whatsapp import (
    WHATSAPP_TEMPLATES,
    build_cloud_api_template,
    format_k,
    render_whatsapp_template,
)

FIXTURE_TO = "+260971234567"
FIXTURE_ORDER = "ord-abc123"
FIXTURE_TRACK = "https://vergeo5.com/en/orders/ord-abc123"
MONEY_NGEWEE = 123_456
MONEY_FORMATTED = "K1,234.56"
STATIC_BODY_TEMPLATES = frozenset({"rfq_opened", "rfq_reply"})


@pytest.fixture
def base_payload() -> dict[str, Any]:
    return {
        "to": FIXTURE_TO,
        "locale": "en",
        "order_reference": FIXTURE_ORDER,
    }


def test_format_k_ngwee_correct() -> None:
    assert format_k(MONEY_NGEWEE) == MONEY_FORMATTED
    assert format_k(0) == "K0.00"
    assert format_k(1) == "K0.01"


@pytest.mark.parametrize("template_id", list(WHATSAPP_TEMPLATES.keys()))
def test_each_template_renders_with_fixture_vars(
    template_id: str,
    base_payload: dict[str, Any],
) -> None:
    payload = _fixture_payload_for(template_id, base_payload)
    rendered = render_whatsapp_template(template_id, payload)
    assert rendered.template_id == template_id
    assert rendered.to_e164 == FIXTURE_TO
    assert rendered.language_code == "en"
    if template_id in STATIC_BODY_TEMPLATES:
        assert rendered.body_parameters == ()
    else:
        assert len(rendered.body_parameters) >= 1

    if template_id == "order_confirmed":
        assert rendered.body_parameters[1] == MONEY_FORMATTED
    if template_id == "payment_received":
        assert MONEY_FORMATTED in rendered.body_parameters[0]
    if template_id == "vendor_new_order":
        assert rendered.body_parameters[2] == "2"
    if template_id == "otp_login":
        assert rendered.body_parameters[0] == "482913"
        assert rendered.button_parameters == ("482913",)


def _fixture_payload_for(template_id: str, base: dict[str, Any]) -> dict[str, Any]:
    payload = dict(base)
    if template_id == "order_confirmed":
        payload["total_ngwee"] = MONEY_NGEWEE
        payload["track_url"] = FIXTURE_TRACK
    elif template_id == "payment_received":
        payload["amount_ngwee"] = MONEY_NGEWEE
    elif template_id == "order_shipped":
        payload["tracking_info"] = f"Track: {FIXTURE_TRACK}"
    elif template_id == "order_ready_pickup":
        payload["pickup_details"] = "Collect at Kamwala Trading, stand 12."
    elif template_id == "order_delivered":
        payload["review_url"] = f"{FIXTURE_TRACK}/review"
    elif template_id == "vendor_new_order":
        payload["product_title"] = "Samsung A15 128GB"
        payload["quantity"] = 2
    elif template_id == "otp_login":
        payload["otp_code"] = "482913"
    elif template_id == "rfq_job_broadcast":
        payload["category"] = "home_services"
        payload["service_area"] = "Lusaka"
        payload["description_preview"] = "Fix kitchen sink"
    elif template_id == "rfq_quoted":
        payload["quote_price_ngwee"] = MONEY_NGEWEE
    elif template_id == "service_quote_accepted":
        payload["deposit_ngwee"] = MONEY_NGEWEE
        payload["total_job_ngwee"] = MONEY_NGEWEE * 2
    elif template_id == "compliance_confirmation":
        payload["confirmation_body"] = (
            "You have been unsubscribed from Convergeo marketing messages."
        )
    elif template_id == "event_cancelled":
        payload["event_title"] = "Jazz Night"
        payload["event_date"] = "15 Aug 2026, 18:00 UTC"
        payload["refund_detail"] = (
            "Your refund has been queued for review; no payout has been sent yet."
        )
    elif template_id == "event_schedule_changed":
        payload["event_title"] = "Jazz Night"
        payload["event_date"] = "20 Aug 2026, 18:00 UTC"
        payload["venue"] = "Lusaka Showgrounds"
    elif template_id == "courier_dispatch_request":
        payload["pickup_line"] = "Kamwala Trading - Stand 12"
        payload["dropoff_line"] = "Woodlands, opposite Total"
        payload["items_line"] = "2 x Samsung A15"
        payload["cod_line"] = f"Collect cash on delivery: {MONEY_FORMATTED}"
        payload["contacts_line"] = "Pickup +260970000001; Customer +260970000002"
    elif template_id == "dispatch_stale_alert":
        payload["courier_name"] = "TownStar"
        payload["minutes_waiting"] = 47
    elif template_id == "order_cancelled":
        payload["refund_detail"] = "Your refund is being processed."
    elif template_id in {"payment_failed", "payout_failed"}:
        payload["amount_ngwee"] = MONEY_NGEWEE
    elif template_id == "refund_sent":
        payload["amount_ngwee"] = MONEY_NGEWEE
        payload["destination_label"] = "MTN number ending 1234"
    elif template_id == "payout_sent":
        payload["amount_ngwee"] = MONEY_NGEWEE
        payload["fee_ngwee"] = 850
        payload["net_ngwee"] = MONEY_NGEWEE - 850
        payload["destination_label"] = "MTN number ending 1234"
    elif template_id == "order_completed":
        payload["order_url"] = FIXTURE_TRACK
    elif template_id == "ticket_issued":
        payload["event_title"] = "Jazz Night"
        payload["ticket_url"] = "https://vergeo5.com/en/account/tickets"
    elif template_id == "dispute_resolved":
        payload["resolution_summary"] = "We refunded you in full."
    elif template_id == "vendor_order_unconfirmed_alert":
        payload["vendor_name"] = "Kamwala Trading"
        payload["minutes_waiting"] = 35
    elif template_id == "gift_recipient_notice":
        payload["recipient_name"] = "Mary"
        payload["sender_name"] = "Chanda"
        payload["shop_name"] = "Kamwala Trading"
    elif template_id == "gift_ready_pickup":
        payload["shop_name"] = "Kamwala Trading"
        payload["pickup_pin"] = "482913"
    elif template_id == "birthday_greeting":
        payload["coupon_code"] = "BDAY-ABC123"
        payload["amount_ngwee"] = 2_000
        payload["min_spend_ngwee"] = 20_000
        payload["valid_days"] = 14
    elif template_id == "points_earned":
        payload["points"] = 120
        payload["balance"] = 480
        payload["threshold"] = 500
    elif template_id == "vendor_weekly_digest":
        payload["shop_name"] = "Kamwala Trading"
        payload["orders"] = 12
        payload["sales_ngwee"] = MONEY_NGEWEE
        payload["top_item"] = "Samsung A15"
        payload["new_followers"] = 3
        payload["pending_actions"] = 2
        payload["next_payout_ngwee"] = MONEY_NGEWEE
    return payload


def test_payment_received_i18n_slot(base_payload: dict[str, Any]) -> None:
    payload = {
        **base_payload,
        "locale": "bem",
        "amount_ngwee": MONEY_NGEWEE,
        "i18n_slots": {
            "trust_narrative": (
                f"K{MONEY_FORMATTED[1:]} yenu yikwata bwino na Convergeo mpaka kufika."
            ),
        },
    }
    rendered = render_whatsapp_template("payment_received", payload)
    assert rendered.language_code == "bem_ZM"
    assert "yikwata bwino" in rendered.body_parameters[0]


@pytest.mark.parametrize(
    ("http_status", "error_code", "error_subcode", "message", "expected"),
    [
        (429, None, None, "Too many requests", FailureKind.RETRYABLE),
        (503, None, None, "Service unavailable", FailureKind.RETRYABLE),
        (500, None, None, "Internal error", FailureKind.UNCERTAIN),
        (502, None, None, "Bad gateway", FailureKind.UNCERTAIN),
        (504, None, None, "Gateway timeout", FailureKind.UNCERTAIN),
        (408, None, None, "Request timeout", FailureKind.UNCERTAIN),
        (400, 100, 132001, "Template name does not exist", FailureKind.PERMANENT),
        (400, 100, 131026, "Recipient is not a valid WhatsApp user", FailureKind.PERMANENT),
        (400, 100, 132000, "Number of parameters does not match", FailureKind.PERMANENT),
    ],
)
def test_error_taxonomy(
    http_status: int,
    error_code: int | None,
    error_subcode: int | None,
    message: str,
    expected: FailureKind,
) -> None:
    assert (
        classify_whatsapp_error(
            http_status=http_status,
            error_code=error_code,
            error_subcode=error_subcode,
            error_message=message,
        )
        == expected
    )


@pytest.mark.asyncio
async def test_send_builds_cloud_api_payload_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"messages": [{"id": "wamid.test"}]})

    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")

    transport = httpx.MockTransport(handler)
    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=transport))
    message = OutboxMessage(
        id="outbox-1",
        dedupe_key="order_confirmed:ord-abc123:whatsapp",
        channel="whatsapp",
        template="order_confirmed",
        payload={
            "to": FIXTURE_TO,
            "locale": "en",
            "order_reference": FIXTURE_ORDER,
            "total_ngwee": MONEY_NGEWEE,
            "track_url": FIXTURE_TRACK,
        },
    )

    result = await adapter.send(message)
    assert result.success is True
    assert result.provider_message_id == "wamid.test"

    assert captured["url"] == "https://graph.facebook.com/v23.0/1234567890/messages"
    assert captured["headers"]["authorization"] == "Bearer test-token"

    body = captured["body"]
    assert body["messaging_product"] == "whatsapp"
    assert body["to"] == FIXTURE_TO
    assert body["type"] == "template"
    assert body["template"]["name"] == "order_confirmed"
    assert body["template"]["language"] == {"code": "en"}
    params = body["template"]["components"][0]["parameters"]
    assert params[0]["text"] == FIXTURE_ORDER
    assert params[1]["text"] == MONEY_FORMATTED
    assert params[2]["text"] == FIXTURE_TRACK


@pytest.mark.asyncio
async def test_send_rate_limit_is_retryable(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"message": "Rate limit hit", "code": 130429}},
        )

    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")

    transport = httpx.MockTransport(handler)
    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=transport))
    message = OutboxMessage(
        id="outbox-2",
        dedupe_key="order_confirmed:ord-xyz:whatsapp",
        channel="whatsapp",
        template="order_confirmed",
        payload=_fixture_payload_for(
            "order_confirmed",
            {"to": FIXTURE_TO, "locale": "en", "order_reference": FIXTURE_ORDER},
        ),
    )

    result = await adapter.send(message)
    assert result.success is False
    assert result.failure_kind == FailureKind.RETRYABLE


@pytest.mark.asyncio
async def test_send_invalid_template_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "Template name does not exist in the translation",
                    "code": 100,
                    "error_subcode": 132001,
                }
            },
        )

    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")

    transport = httpx.MockTransport(handler)
    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=transport))
    message = OutboxMessage(
        id="outbox-3",
        dedupe_key="order_confirmed:ord-bad:whatsapp",
        channel="whatsapp",
        template="order_confirmed",
        payload=_fixture_payload_for(
            "order_confirmed",
            {"to": FIXTURE_TO, "locale": "en", "order_reference": FIXTURE_ORDER},
        ),
    )

    result = await adapter.send(message)
    assert result.success is False
    assert result.failure_kind == FailureKind.PERMANENT


def test_build_cloud_api_template_otp_has_button() -> None:
    rendered = render_whatsapp_template(
        "otp_login",
        {"to": FIXTURE_TO, "locale": "en", "otp_code": "482913"},
    )
    payload = build_cloud_api_template(rendered)
    components = payload["template"]["components"]
    assert components[0]["type"] == "body"
    assert components[1]["type"] == "button"
    assert components[1]["sub_type"] == "url"
    assert components[1]["parameters"][0]["text"] == "482913"


def test_access_token_fallback_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "fallback-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "999")

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer fallback-token"
        return httpx.Response(200, json={"messages": [{"id": "wamid.fb"}]})

    async def _run() -> None:
        transport = httpx.MockTransport(handler)
        adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=transport))
        message = OutboxMessage(
            id="outbox-4",
            dedupe_key="otp:1:whatsapp",
            channel="whatsapp",
            template="otp_login",
            payload={"to": FIXTURE_TO, "locale": "en", "otp_code": "123456"},
        )
        result = await adapter.send(message)
        assert result.success is True

    import asyncio

    asyncio.run(_run())


def test_payout_sent_maps_gross_fee_net_destination() -> None:
    from app.services.notifications.templates.whatsapp import _map_payout_sent

    assert _map_payout_sent(
        {
            "amount_ngwee": 15_000,
            "fee_ngwee": 850,
            "net_ngwee": 14_150,
            "destination_label": "MTN ••9005",
        }
    ) == ("K150.00", "K8.50", "K141.50", "MTN ••9005")
    # Platform absorbs the fee: K0.00 and net equals gross.
    assert _map_payout_sent({"amount_ngwee": 1_726, "fee_ngwee": 0}) == (
        "K17.26",
        "K0.00",
        "K17.26",
        "Mobile Money number",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (httpx.ReadTimeout("slow"), FailureKind.UNCERTAIN),
        (httpx.RemoteProtocolError("dropped"), FailureKind.UNCERTAIN),
        (httpx.ConnectTimeout("no route"), FailureKind.RETRYABLE),
        (httpx.ConnectError("refused"), FailureKind.RETRYABLE),
    ],
)
async def test_transport_errors_are_uncertain_unless_the_request_never_left(
    monkeypatch: pytest.MonkeyPatch,
    error: httpx.HTTPError,
    expected: FailureKind,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise error

    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    adapter = WhatsAppAdapter(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    message = OutboxMessage(
        id="outbox-t",
        dedupe_key="order_confirmed:ord-timeout:whatsapp",
        channel="whatsapp",
        template="order_confirmed",
        payload=_fixture_payload_for(
            "order_confirmed",
            {"to": FIXTURE_TO, "locale": "en", "order_reference": FIXTURE_ORDER},
        ),
    )

    result = await adapter.send(message)

    assert result.success is False
    assert result.failure_kind == expected
