"""Outbox log lines never carry the dedupe key, which can hold a WhatsApp message id."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import httpx
import pytest
from app.logging import JsonFormatter
from app.routers.webhooks_whatsapp import _enqueue_opt_confirmation
from app.services.notifications.adapters import whatsapp
from app.services.notifications.adapters.base import NoopAdapter, OutboxMessage
from app.services.notifications.dedupe import log_hash
from app.services.notifications.fallback import (
    FallbackDecision,
    FallbackReason,
    log_fallback_decision,
)
from app.services.notifications.staging_allowlist import AllowlistAdapter

WAMID = "wamid.HBgMMjYwOTcxNzE1MjcwFQIAEhggABC123"
KEY = f"wa_vendor_session:{WAMID}:whatsapp"


def _message() -> OutboxMessage:
    return OutboxMessage(
        id="row-1",
        dedupe_key=KEY,
        channel="whatsapp",
        template="wa_session_text",
        payload={"to": "+260971715270"},
    )


def _printed(caplog: pytest.LogCaptureFixture) -> str:
    """The lines exactly as the app's stdout handler writes them."""
    return "\n".join(JsonFormatter().format(record) for record in caplog.records)


def _held(caplog: pytest.LogCaptureFixture) -> str:
    """Everything on the records, which is what an error tracker reads."""
    return "\n".join(str(record.__dict__) for record in caplog.records)


PHONE_KEY = "dispatch_stale_alert:job-1:assigned:+260971715270:whatsapp"


@pytest.mark.parametrize("mode", ["blocked", "sent", "refused", "transport"])
def test_whatsapp_sender_lines_print_a_hash_and_no_phone_digits(
    mode: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _answer(request: httpx.Request) -> httpx.Response:
        if mode == "transport":
            raise httpx.ConnectError("down", request=request)
        if mode == "refused":
            return httpx.Response(400, json={"error": {"code": 100, "message": "bad"}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.sent"}]})

    monkeypatch.setattr(whatsapp, "whatsapp_recipient_allowed", lambda _to: mode != "blocked")
    monkeypatch.setattr(
        whatsapp,
        "render_whatsapp_template",
        lambda *_a: SimpleNamespace(
            to_e164="+260971715270", phone_number_id_env="X", token_env="Y"
        ),
    )
    monkeypatch.setattr(whatsapp, "build_cloud_api_template", lambda _r: {})
    adapter = whatsapp.WhatsAppAdapter(
        phone_number_id="1",
        access_token="t",
        api_version="v1",
        client=httpx.AsyncClient(transport=httpx.MockTransport(_answer)),
    )
    caplog.set_level(logging.INFO, logger=whatsapp.__name__)
    message = OutboxMessage(
        id="row-1", dedupe_key=PHONE_KEY, channel="whatsapp", template="t", payload={}
    )
    asyncio.run(adapter.send(message))
    records = [r for r in caplog.records if r.name == whatsapp.__name__]
    [record] = records
    assert record.dedupe_entity_hash == log_hash("job-1:assigned:+260971715270")  # type: ignore[attr-defined]
    assert "dedupe_entity_hash" in JsonFormatter().format(record)
    assert "715270" not in JsonFormatter().format(record)
    held = {k: v for k, v in record.__dict__.items() if k.startswith("dedupe_")}
    assert "715270" not in str(held)


@pytest.mark.parametrize(
    "adapter",
    [NoopAdapter(), AllowlistAdapter(inner=NoopAdapter(), allowed=frozenset())],
    ids=["base", "staging-allowlist"],
)
def test_send_lines_print_a_hash_and_never_the_key(
    adapter: NoopAdapter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    asyncio.run(adapter.send(_message()))
    printed = _printed(caplog)
    assert f'"dedupe_entity_hash": "{log_hash(WAMID)}"' in printed
    assert '"dedupe_event_type": "wa_vendor_session"' in printed
    for text in (printed, _held(caplog)):
        assert WAMID not in text
        assert "ABC123" not in text


def test_an_ops_alert_key_ending_in_a_phone_prints_none_of_its_digits(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    message = _message()
    message = OutboxMessage(
        id=message.id,
        dedupe_key="dispatch_stale_alert:job-1:assigned:+260971715270:whatsapp",
        channel="whatsapp",
        template=message.template,
        payload={},
    )
    asyncio.run(NoopAdapter().send(message))
    assert "715270" not in _printed(caplog) + _held(caplog)


def test_an_error_quoting_a_row_prints_only_its_type(caplog: pytest.LogCaptureFixture) -> None:
    class _Broken:
        def table(self, _name: str) -> object:
            raise RuntimeError(f"Failing row contains (+260971715270, {WAMID})")

    _enqueue_opt_confirmation(
        _Broken(),
        profile={"id": "p1", "locale": "en", "phone": "+260971715270"},
        kind="stop",
        inbound_message_id=WAMID,
    )
    [record] = [r for r in caplog.records if r.levelno == logging.WARNING]
    printed = JsonFormatter().format(record)
    assert '"error_type": "RuntimeError"' in printed
    for text in (printed, _held(caplog)):
        assert "715270" not in text
        assert WAMID not in text


def test_the_fallback_line_never_holds_the_whole_entity_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    decision = FallbackDecision(
        from_channel="whatsapp",
        next_channel="email",
        reason=next(iter(FallbackReason)),
        detail="test",
    )
    log_fallback_decision(decision, entity_id=WAMID, event_type="wa_vendor_session")
    assert WAMID not in _printed(caplog) + _held(caplog)
    assert "ABC123" not in _held(caplog)
