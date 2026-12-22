"""Stock plus and minus only when wa_vendor_stock is on."""

from __future__ import annotations

from typing import Any

import pytest
from app.errors import AppError
from app.services.whatsapp.vendor_stock import handle_vendor_stock

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
LISTING_ID = "66666666-6666-4666-8666-666666666666"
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

    def order(self, *_a: Any, **_k: Any) -> _Query:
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
        "feature_flags": [{"flag": "wa_vendor_stock", "enabled": enabled}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "vendors": [
            {"id": VENDOR_ID, "owner_user_id": OWNER_ID, "status": "active", "kyc_tier": 1}
        ],
        "vendor_listings": [
            {
                "id": LISTING_ID,
                "vendor_id": VENDOR_ID,
                "title_override": "Copy paper",
                "status": "active",
                "sale_unit": "each",
                "unit_step_milli": 1000,
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def test_flag_off_does_not_adjust(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    called = False

    def _adjust(*_a: Any, **_k: Any) -> dict[str, Any]:
        nonlocal called
        called = True
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=False))
    handled = handle_vendor_stock(
        client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k1"
    )
    assert handled is False
    assert called is False


def test_plus_one_calls_the_stock_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    seen: dict[str, Any] = {}

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handled = handle_vendor_stock(
        client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k2"
    )
    assert handled is True
    assert seen["p_delta"] == 1
    assert seen["p_listing_id"] == LISTING_ID
    assert seen["p_vendor_id"] == VENDOR_ID
    assert seen["p_actor_id"] == OWNER_ID
    assert "+1" in client.inserts[-1]["payload"]["body"]


def test_a_repeated_delivery_reuses_one_operation_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    operations: list[str] = []

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        operations.append(kwargs["p_operation_id"])
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    for message_id in ("k3", "k3", "k4"):
        handle_vendor_stock(
            client, phone=PHONE, text="stock Copy paper +1", inbound_message_id=message_id
        )
    assert operations[0] == operations[1] != operations[2]


def test_a_catalogue_listing_is_found_by_product_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    seen: dict[str, Any] = {}

    def _adjust(_service: Any, **kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    world = _world(enabled=True)
    world["vendor_listings"][0].update(title_override=None, products={"name": "A4 ream"})
    client = _Client(world)
    handle_vendor_stock(client, phone=PHONE, text="stock A4 ream +2", inbound_message_id="k5")
    assert seen["p_listing_id"] == LISTING_ID
    assert "A4 ream" in client.inserts[-1]["payload"]["body"]


def test_branch_stock_is_sent_to_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)

    def _adjust(_service: Any, **_k: Any) -> dict[str, Any]:
        raise AppError("stock.location_required", "Stock adjustment was rejected", 409)

    monkeypatch.setattr("app.services.whatsapp.vendor_stock.adjust_stock", _adjust)
    client = _Client(_world(enabled=True))
    handle_vendor_stock(client, phone=PHONE, text="stock Copy paper +1", inbound_message_id="k6")
    body = client.inserts[-1]["payload"]["body"]
    assert "per branch" in body and "again" not in body
