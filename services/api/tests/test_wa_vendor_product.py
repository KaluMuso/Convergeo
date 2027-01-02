"""A WhatsApp product becomes a draft only when wa_vendor_add_product is on."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.services.whatsapp.vendor_product import handle_add_product
from tests.confirmed_phone_fixtures import ConfirmedPhones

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
        self._single = False
        self._pending: dict[str, Any] | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append((column, value))
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self._filters.append((column, None))
        return self

    def limit(self, *_a: Any) -> _Query:
        return self

    def order(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def maybe_single(self) -> _Query:
        self._single = True
        return self

    def insert(self, row: dict[str, Any]) -> _Query:
        self._pending = row
        return self

    def execute(self) -> _Resp:
        if self._pending is not None:
            self._world.setdefault(self._table, []).append(self._pending)
            return _Resp([self._pending])
        rows = list(self._world.get(self._table, []))
        for column, expected in self._filters:
            rows = [row for row in rows if row.get(column) == expected]
        if self._single:
            return _Resp(rows[0] if rows else None)  # type: ignore[arg-type]
        return _Resp(rows)


class _Client:
    def __init__(self, world: dict[str, list[dict[str, Any]]]) -> None:
        self.world = world
        self.auth = ConfirmedPhones(world)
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
        "whatsapp_vendor_numbers": [
            {"vendor_id": VENDOR_ID, "phone": PHONE, "revoked_at": None}
        ],
        "vendors": [
            {"id": VENDOR_ID, "owner_user_id": OWNER_ID, "status": "active", "kyc_tier": 1}
        ],
        "categories": [
            {
                "id": CATEGORY_ID,
                "name": "Stationery",
                "commission_key": "default",
                "prohibited": False,
                "status": "published",
                "show_in_vendor": True,
            }
        ],
        "vendor_listings": [
            {"id": "old", "vendor_id": VENDOR_ID, "category_id": CATEGORY_ID},
        ],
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


def _cap(monkeypatch: pytest.MonkeyPatch, *, count: int = 1, limit: int = 5) -> None:
    limits = SimpleNamespace(
        listing_count=count, quota=SimpleNamespace(max_listings=limit), kyc_tier=1
    )
    monkeypatch.setattr(
        "app.services.whatsapp.vendor_product.load_vendor_cap_limits_by_id",
        lambda *_a, **_k: limits,
    )


def _drafts(client: _Client) -> list[dict[str, Any]]:
    return [row for row in client.world["vendor_listings"] if row["id"] != "old"]


def _add(client: _Client, message_id: str = "p2") -> bool:
    return handle_add_product(
        client,
        phone=PHONE,
        text="add Copy paper 85.50",
        inbound_message_id=message_id,
        photo_id="media-1",
    )


def test_add_saves_a_draft_through_the_real_listing_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _allow(monkeypatch)
    _cap(monkeypatch)
    client = _Client(_world(enabled=True))
    assert _add(client) is True
    [draft] = _drafts(client)
    assert draft["status"] == "draft"
    assert draft["price_ngwee"] == 8550
    assert draft["category_id"] == CATEGORY_ID
    assert draft["vendor_id"] == VENDOR_ID
    assert "media-1" not in draft["description"]
    assert "Approve" not in draft["description"]
    assert "not for sale" in client.inserts[-1]["payload"]["body"]


def test_a_repeated_delivery_makes_one_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    _cap(monkeypatch)
    client = _Client(_world(enabled=True))
    _add(client)
    _add(client)
    assert len(_drafts(client)) == 1
    _add(client, "p3")
    assert len(_drafts(client)) == 2


def test_the_kyc_listing_cap_applies(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    _cap(monkeypatch, count=5, limit=5)
    client = _Client(_world(enabled=True))
    assert _add(client) is True
    assert _drafts(client) == []
    assert "listing limit" in client.inserts[-1]["payload"]["body"]


def test_no_category_is_guessed_for_an_empty_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    _cap(monkeypatch)
    world = _world(enabled=True)
    world["vendor_listings"] = []
    client = _Client(world)
    assert _add(client) is True
    assert world["vendor_listings"] == []
    assert "pick a category" in client.inserts[-1]["payload"]["body"]
