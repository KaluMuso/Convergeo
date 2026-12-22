"""Outbox log lines never carry the dedupe key, which can hold a WhatsApp message id."""

from __future__ import annotations

import asyncio
import logging

import pytest
from app.logging import JsonFormatter
from app.services.notifications.adapters.base import NoopAdapter, OutboxMessage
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


@pytest.mark.parametrize(
    "adapter",
    [NoopAdapter(), AllowlistAdapter(inner=NoopAdapter(), allowed=frozenset())],
    ids=["base", "staging-allowlist"],
)
def test_send_lines_print_the_tail_and_never_the_key(
    adapter: NoopAdapter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    asyncio.run(adapter.send(_message()))
    printed = _printed(caplog)
    assert '"dedupe_entity_tail": "ABC123"' in printed
    assert '"dedupe_event_type": "wa_vendor_session"' in printed
    for text in (printed, _held(caplog)):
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
    assert "ABC123" in _held(caplog)
