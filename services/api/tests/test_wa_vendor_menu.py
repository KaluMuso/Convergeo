"""Vendor WhatsApp menu stays silent unless its flag and the allowlist are on."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.whatsapp.vendor_menu import handle_vendor_menu

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
ORDER_ID = "33333333-3333-4333-8333-333333333333"
PHONE = "+260971000099"


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Query:
    def __init__(self, table: str, world: dict[str, list[dict[str, Any]]]) -> None:
        self._table = table
        self._world = world
        self._filters: list[tuple[str, Any]] = []

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append((column, value))
        return self

    def in_(self, column: str, values: list[str]) -> _Query:
        self._filters.append((column, set(values)))
        return self

    def limit(self, *_a: Any) -> _Query:
        return self

    def execute(self) -> _Resp:
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
            if isinstance(expected, set):
                rows = [row for row in rows if row.get(column) in expected]
            else:
                rows = [row for row in rows if row.get(column) == expected]
        return _Resp(rows)


class _Client:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.inserts: list[dict[str, Any]] = []

    def table(self, name: str) -> Any:
        if name == "notification_outbox":
            return _Insert(self)
        return _Query(name, self.world)


class _Insert:
    def __init__(self, client: _Client) -> None:
        self._client = client
        self._row: dict[str, Any] = {}

    def insert(self, row: dict[str, Any]) -> _Insert:
        self._row = row
        return self

    def execute(self) -> _Resp:
        self._client.inserts.append(self._row)
        return _Resp([self._row])


def _world(*, menu: bool) -> dict[str, list[dict[str, Any]]]:
    return {
        "feature_flags": [{"flag": "wa_vendor_menu", "enabled": menu}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "vendors": [
            {
                "id": VENDOR_ID,
                "owner_user_id": OWNER_ID,
                "status": "active",
                "kyc_tier": 1,
            }
        ],
        "orders": [
            {
                "id": ORDER_ID,
                "vendor_id": VENDOR_ID,
                "status": "placed",
                "fulfilment": "pickup",
                "total_ngwee": 8500,
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def test_flag_off_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=False))
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m1") is False
    assert client.inserts == []


def test_hi_queues_the_menu_when_the_flag_and_allowlist_are_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m2") is True
    assert client.inserts[0]["template"] == "wa_session_text"
    assert "ORDERS" in client.inserts[0]["payload"]["body"]
    assert client.inserts[0]["payload"]["to"] == PHONE


def test_stranger_gets_nothing_even_when_the_flag_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    assert (
        handle_vendor_menu(
            client, phone="+260971000098", text="orders", inbound_message_id="m3"
        )
        is False
    )
    assert client.inserts == []


def test_accept_uses_the_guarded_transition(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(menu=True))
    calls: list[dict[str, Any]] = []

    class _Status:
        value = "confirmed"

    class _Outcome:
        to_status = _Status()

    def _transition(**kwargs: Any) -> _Outcome:
        calls.append(kwargs)
        return _Outcome()

    monkeypatch.setattr("app.services.whatsapp.vendor_menu.transition_order", _transition)
    assert (
        handle_vendor_menu(client, phone=PHONE, text="accept 33333333", inbound_message_id="m4")
        is True
    )
    assert calls[0]["order_id"] == ORDER_ID
    assert calls[0]["event"].value == "confirm"
    assert calls[0]["actor_id"] == OWNER_ID
    assert "confirmed" in client.inserts[-1]["payload"]["body"]
