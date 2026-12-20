"""Fail-closed production guard: credentials alone never put real users on WhatsApp."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from app.services.notifications.adapters.base import FailureKind, OutboxMessage
from app.services.notifications.adapters.whatsapp import WhatsAppAdapter, whatsapp_configured
from app.services.notifications.whatsapp_guard import (
    whatsapp_recipient_allowed,
    whatsapp_send_enabled,
)

ALLOWED = "+260971000001"
OTHER = "+260971000002"


def _message(to: str) -> OutboxMessage:
    return OutboxMessage(
        id="outbox-guard",
        dedupe_key=f"order_confirmed:ord-guard:{to}",
        channel="whatsapp",
        template="order_confirmed",
        payload={
            "to": to,
            "locale": "en",
            "order_reference": "ord-guard",
            "total_ngwee": 12345,
            "track_url": "https://vergeo5.com/track/ord-guard",
        },
    )


def _adapter(calls: list[Any]) -> WhatsAppAdapter:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"messages": [{"id": "wamid.guard"}]})

    return WhatsAppAdapter(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


@pytest.fixture
def creds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")


def test_defaults_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WHATSAPP_SEND_ENABLED", raising=False)
    monkeypatch.delenv("WHATSAPP_PROD_ALLOWLIST", raising=False)
    assert whatsapp_send_enabled() is False
    assert whatsapp_recipient_allowed(ALLOWED) is False


def test_credentials_alone_do_not_make_whatsapp_live(
    monkeypatch: pytest.MonkeyPatch, creds: None
) -> None:
    monkeypatch.delenv("WHATSAPP_SEND_ENABLED", raising=False)
    assert whatsapp_configured() is False
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    assert whatsapp_configured() is True


def test_empty_allowlist_means_nobody_even_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "")
    assert whatsapp_recipient_allowed(ALLOWED) is False
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", " , ")
    assert whatsapp_recipient_allowed(ALLOWED) is False


def test_allowlist_matches_digits_and_star_opens_all(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "260971000001, +260971000009")
    assert whatsapp_recipient_allowed(ALLOWED) is True
    assert whatsapp_recipient_allowed("260971000001") is True
    assert whatsapp_recipient_allowed(OTHER) is False
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "*")
    assert whatsapp_recipient_allowed(OTHER) is True


def test_kill_switch_beats_star_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "*")
    for value in ("", "false", "1", "yes"):
        monkeypatch.setenv("WHATSAPP_SEND_ENABLED", value)
        assert whatsapp_recipient_allowed(ALLOWED) is False


@pytest.mark.asyncio
async def test_adapter_blocks_when_switch_off_with_no_http(
    monkeypatch: pytest.MonkeyPatch, creds: None
) -> None:
    monkeypatch.delenv("WHATSAPP_SEND_ENABLED", raising=False)
    calls: list[Any] = []
    result = await _adapter(calls).send(_message(ALLOWED))
    assert result.success is False
    assert result.failure_kind is FailureKind.PERMANENT
    assert calls == []


@pytest.mark.asyncio
async def test_adapter_blocks_non_allowlisted_and_allows_listed(
    monkeypatch: pytest.MonkeyPatch, creds: None
) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", ALLOWED)
    calls: list[Any] = []
    adapter = _adapter(calls)
    blocked = await adapter.send(_message(OTHER))
    assert blocked.success is False
    assert blocked.failure_kind is FailureKind.PERMANENT
    assert calls == []
    sent = await adapter.send(_message(ALLOWED))
    assert sent.success is True
    assert len(calls) == 1
