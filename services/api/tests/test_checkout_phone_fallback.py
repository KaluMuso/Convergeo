"""WhatsApp order updates to the checkout contact phone (pilot fallback, default OFF)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.services.notifications import dispatcher as dispatcher_module
from app.services.notifications.adapters.base import NoopAdapter
from app.services.notifications.checkout_phone_fallback import (
    FALLBACK_TEMPLATES,
    lookup_checkout_contact_phone,
)
from app.services.notifications.dispatcher import NotificationDispatcher
from app.supabase_client import SupabaseServiceClient
from tests.test_dispatcher import InMemoryOutboxStore, _seed_row


@pytest.fixture
def store() -> InMemoryOutboxStore:
    return InMemoryOutboxStore()


@pytest.fixture
def noop() -> NoopAdapter:
    return NoopAdapter()


@pytest.fixture
def dispatcher(store: InMemoryOutboxStore, noop: NoopAdapter) -> NotificationDispatcher:
    service = SupabaseServiceClient(MagicMock())
    service._client = store  # type: ignore[assignment]
    return NotificationDispatcher(
        service,
        {"whatsapp": noop, "sms": noop, "email": noop},
        batch_size=10,
        max_attempts=3,
        backoff_base_seconds=60,
        channel_pace_seconds={"whatsapp": 0, "sms": 0, "email": 0},
    )


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._filters: dict[str, Any] = {}

    def select(self, *_: Any) -> _Query:
        return self

    def eq(self, key: str, value: Any) -> _Query:
        self._filters[key] = value
        return self

    def limit(self, *_: Any) -> _Query:
        return self

    def maybe_single(self) -> _Query:
        return self

    def execute(self) -> Any:
        rows = [r for r in self._rows if all(r.get(k) == v for k, v in self._filters.items())]
        return SimpleNamespace(data=rows[0] if rows else None)


class _Client:
    def __init__(self, **tables: list[dict[str, Any]]) -> None:
        self.tables = tables

    def table(self, name: str) -> _Query:
        rows = self.tables.get(name, [])
        query = _Query(rows)
        if name == "feature_flags":
            # The flag read expects a list payload.
            query.maybe_single = lambda: query  # type: ignore[method-assign]
            original = query.execute

            def execute() -> Any:
                data = original().data
                return SimpleNamespace(data=[data] if data else [])

            query.execute = execute  # type: ignore[method-assign]
        return query


def _client(*, flag: bool | None = True, phone: str | None = "+260971234567") -> _Client:
    flags = [] if flag is None else [{"flag": "whatsapp_checkout_phone_fallback", "enabled": flag}]
    return _Client(
        feature_flags=flags,
        orders=[{"id": "ord-1", "customer_id": "user-1", "checkout_group_id": "grp-1"}],
        checkout_groups=[{"id": "grp-1", "contact_phone": phone}],
    )


def _lookup(client: _Client, template: str = "order_confirmed", user: str = "user-1") -> Any:
    return lookup_checkout_contact_phone(
        client, template=template, payload={"order_id": "ord-1"}, user_id=user
    )


def test_returns_typed_phone_for_order_status_template_when_flag_on() -> None:
    assert _lookup(_client()) == "+260971234567"


@pytest.mark.parametrize("flag", [False, None])
def test_flag_off_or_missing_returns_nothing(flag: bool | None) -> None:
    assert _lookup(_client(flag=flag)) is None


@pytest.mark.parametrize(
    "template", ["order_shipped", "order_ready_pickup", "birthday_greeting", "points_earned"]
)
def test_templates_outside_the_allowlist_never_use_the_fallback(template: str) -> None:
    assert template not in FALLBACK_TEMPLATES
    assert _lookup(_client(), template=template) is None


def test_other_buyers_order_is_refused() -> None:
    assert _lookup(_client(), user="someone-else") is None


@pytest.mark.parametrize("phone", [None, "", "0971234567", "+260123456789", "+15551234567"])
def test_only_zambian_e164_mobiles_are_used(phone: str | None) -> None:
    assert _lookup(_client(phone=phone)) is None


def test_payload_without_order_id_returns_nothing() -> None:
    assert (
        lookup_checkout_contact_phone(
            _client(), template="order_confirmed", payload={}, user_id="user-1"
        )
        is None
    )


@pytest.mark.asyncio
async def test_dispatcher_sends_whatsapp_to_typed_phone_when_profile_has_none(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.profiles["user-1"] = {"id": "user-1", "phone": None, "locale": "en", "notif_prefs": {}}
    monkeypatch.setattr(
        dispatcher_module, "lookup_checkout_contact_phone", lambda *_a, **_k: "+260971234567"
    )
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-fb",
        payload={"recipient_id": "user-1", "order_id": "ord-1"},
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["whatsapp"]
    assert noop.sent[0].payload["to"] == "+260971234567"


@pytest.mark.asyncio
async def test_confirmed_profile_phone_wins_and_fallback_is_not_consulted(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
    }

    def boom(*_a: Any, **_k: Any) -> str:
        raise AssertionError("fallback must not run when the profile has a phone")

    monkeypatch.setattr(dispatcher_module, "lookup_checkout_contact_phone", boom)
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-win",
        payload={"recipient_id": "user-1", "order_id": "ord-1"},
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert noop.sent[0].payload["to"] == "+260970000000"


@pytest.mark.asyncio
async def test_fallback_phone_is_never_used_for_sms(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.profiles["user-1"] = {"id": "user-1", "phone": None, "locale": "en", "notif_prefs": {}}
    monkeypatch.setattr(
        dispatcher_module, "lookup_checkout_contact_phone", lambda *_a, **_k: "+260971234567"
    )
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-sms",
        channel="sms",
        payload={"recipient_id": "user-1", "order_id": "ord-1"},
    )

    await dispatcher.run_batch()

    assert all(m.payload.get("to") != "+260971234567" for m in noop.sent)
    assert all(m.payload.get("phone") != "+260971234567" for m in noop.sent)
