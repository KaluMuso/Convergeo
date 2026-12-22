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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "recipient",
    ["+260971715270", "+2607613590051", "1260761359005", "a;b", "", "+260761359006"],
)
async def test_non_listed_or_malformed_recipients_blocked(
    monkeypatch: pytest.MonkeyPatch, recipient: str
) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert not (await adapter.send(_msg("whatsapp", to=recipient))).success
    assert inner.sent == []


@pytest.mark.asyncio
async def test_spaces_and_dashes_in_recipient_and_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", " +260 761-359-005 , ")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert (await adapter.send(_msg("sms", phone="+260-761 359005"))).success


@pytest.mark.asyncio
async def test_blocked_send_logs_only_last_three_digits(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    adapter = AllowlistAdapter(NoopAdapter(), load_allowlist())
    message = _msg("whatsapp", to="+260971715270")
    with caplog.at_level("WARNING"):
        await adapter.send(message)
    record = next(r for r in caplog.records if "blocked" in r.getMessage())
    assert record.channel == "whatsapp"  # type: ignore[attr-defined]
    assert not hasattr(record, "dedupe_key")
    assert record.dedupe_entity_tail  # type: ignore[attr-defined]
    assert record.recipient_tail == "270"  # type: ignore[attr-defined]
    assert "971715" not in caplog.text


def test_registry_not_wrapped_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ENV", raising=False)
    assert not any(isinstance(a, AllowlistAdapter) for a in build_adapters().values())


def test_staging_without_allow_outbound_is_noop_not_wrapped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.delenv("STAGING_ALLOW_OUTBOUND", raising=False)
    adapters = build_adapters()
    assert all(isinstance(a, NoopAdapter) for a in adapters.values())


def test_prod_with_allowlist_set_is_not_wrapped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "+260761359005")
    assert not any(isinstance(a, AllowlistAdapter) for a in build_adapters().values())


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", ["a;b", ";", ",", " , ;"])
async def test_malformed_allowlist_blocks_everything(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", raw)
    assert load_allowlist() == frozenset()
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert not (await adapter.send(_msg("whatsapp", to="+260761359005"))).success
    assert not (await adapter.send(_msg("email", email="king@example.com"))).success
    assert inner.sent == []


@pytest.mark.asyncio
async def test_email_with_both_email_and_to_needs_both_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STAGING_OUTBOUND_ALLOWLIST", "a@example.com,b@example.com")
    inner = NoopAdapter()
    adapter = AllowlistAdapter(inner, load_allowlist())
    assert (await adapter.send(_msg("email", email="a@example.com", to="b@example.com"))).success
    blocked = await adapter.send(_msg("email", email="a@example.com", to="c@example.com"))
    assert not blocked.success
    assert len(inner.sent) == 1
