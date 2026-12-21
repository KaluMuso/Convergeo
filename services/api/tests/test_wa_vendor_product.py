"""A WhatsApp product becomes a draft only when wa_vendor_add_product is on."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.whatsapp.vendor_product import handle_add_product

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
CATEGORY_ID = "44444444-4444-4444-8444-444444444444"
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

    def limit(self, *_a: Any) -> _Query:
        return self

    def execute(self) -> _Resp:
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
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


def _world(*, enabled: bool) -> dict[str, list[dict[str, Any]]]:
    return {
        "feature_flags": [{"flag": "wa_vendor_add_product", "enabled": enabled}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "vendors": [
            {"id": VENDOR_ID, "owner_user_id": OWNER_ID, "status": "active", "kyc_tier": 1}
        ],
        "categories": [{"id": CATEGORY_ID, "prohibited": False, "status": "active"}],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def test_flag_off_does_not_create_a_listing(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    called = False

    def _create(*_a: Any, **_k: Any) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr("app.services.whatsapp.vendor_product.create_listing_for_vendor", _create)
    client = _Client(_world(enabled=False))
    assert (
        handle_add_product(client, phone=PHONE, text="add Copy paper 85", inbound_message_id="p1")
        is False
    )
    assert called is False


def test_add_saves_a_draft_in_ngwee(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    seen: dict[str, Any] = {}

    def _create(_service: Any, *, vendor: dict[str, str], body: Any) -> None:
        seen["vendor"] = vendor
        seen["body"] = body

    monkeypatch.setattr("app.services.whatsapp.vendor_product.create_listing_for_vendor", _create)
    client = _Client(_world(enabled=True))
    assert (
        handle_add_product(
            client,
            phone=PHONE,
            text="add Copy paper 85.50",
            inbound_message_id="p2",
            photo_id="media-1",
        )
        is True
    )
    body = seen["body"]
    assert body.publish is False
    assert body.price_ngwee == 8550
    assert body.title_override == "Copy paper"
    assert body.mode == "quick_list"
    assert seen["vendor"]["vendor_id"] == VENDOR_ID
    assert "not for sale" in client.inserts[-1]["payload"]["body"]
