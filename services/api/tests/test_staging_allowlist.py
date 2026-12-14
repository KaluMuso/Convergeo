from __future__ import annotations

import pytest
from app.services.notifications.adapter_registry import build_adapters
from app.services.notifications.adapters.base import NoopAdapter, OutboxMessage
from app.services.notifications.staging_allowlist import AllowlistAdapter, load_allowlist


def _msg(channel: str, **payload: str) -> OutboxMessage:
    key = f"{channel}:{sorted(payload.items())}"
    return OutboxMessage(id="1", dedupe_key=key, channel=channel, template="t", payload=payload)


@pytest.mark.asyncio
async def test_allowed_phone_sent_local_or_international(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert (await adapter.send(_msg("whatsapp", to="+260761359005"))).success
    assert (await adapter.send(_msg("sms", phone="0761359005"))).success
    assert len(inner.sent) == 2


@pytest.mark.asyncio
async def test_other_recipient_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    result = await adapter.send(_msg("whatsapp", to="+260961111111"))
    assert not result.success
    assert inner.sent == []


@pytest.mark.asyncio
async def test_empty_allowlist_and_missing_recipient_fail_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("STAGING_OUTBOUND_ALLOWLIST", raising=False)
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert not (await adapter.send(_msg("whatsapp", to="+260761359005"))).success
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert not (await adapter.send(_msg("whatsapp"))).success
    assert inner.sent == []


@pytest.mark.asyncio
async def test_email_allowlist_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "King@Example.com")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert (await adapter.send(_msg("email", email="king@example.com"))).success
    assert not (await adapter.send(_msg("email", email="other@example.com"))).success


def test_registry_wraps_on_staging_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("STAGING_ALLOW_OUTBOUND", "true")
    assert all(isinstance(a, AllowlistAdapter) for a in build_adapters().values())
    monkeypatch.setenv("ENV", "production")
    assert not any(isinstance(a, AllowlistAdapter) for a in build_adapters().values())
