"""Shop landmark and hours change only when wa_vendor_shop is on."""

from __future__ import annotations

from typing import Any

import pytest
from app.services.whatsapp.vendor_shop import handle_vendor_shop

VENDOR_ID = "11111111-1111-4111-8111-111111111111"
OWNER_ID = "22222222-2222-4222-8222-222222222222"
LOCATION_ID = "55555555-5555-4555-8555-555555555555"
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
        self.updates: list[dict[str, Any]] = []

    def table(self, name: str) -> Any:
        if name == "notification_outbox":
            return _Insert(self)
        return _Query(name, self.world)

    def update_row(self, table: str, row_id: str, values: dict[str, Any]) -> None:
        self.updates.append({"table": table, "id": row_id, "values": values})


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
        "feature_flags": [{"flag": "wa_vendor_shop", "enabled": enabled}],
        "profiles": [{"id": OWNER_ID, "phone": PHONE}],
        "vendors": [
            {
                "id": VENDOR_ID,
                "owner_user_id": OWNER_ID,
                "status": "active",
                "kyc_tier": 1,
                "logo_url": None,
            }
        ],
        "vendor_locations": [
            {
                "id": LOCATION_ID,
                "vendor_id": VENDOR_ID,
                "status": "active",
                "landmark": "Old school",
                "hours": {"mon": {"open": "09:00", "close": "16:00"}},
            }
        ],
    }


def _allow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", PHONE)


def test_flag_off_does_not_change_the_shop(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=False))
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s1"
        )
        is False
    )
    assert client.updates == []


def test_landmark_and_hours_save(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=True))
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="landmark Ibex Hill", inbound_message_id="s2"
        )
        is True
    )
    assert client.updates[0]["values"] == {"landmark": "Ibex Hill"}
    assert (
        handle_vendor_shop(
            client, phone=PHONE, text="hours tue 08:00-17:00", inbound_message_id="s3"
        )
        is True
    )
    saved = client.updates[1]["values"]["hours"]
    assert saved["tue"] == {"open": "08:00", "close": "17:00"}
    assert saved["mon"]["open"] == "09:00"


def test_logo_stays_in_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _Client(_world(enabled=True))
    assert handle_vendor_shop(client, phone=PHONE, text="logo", inbound_message_id="s4") is True
    assert client.updates == []
    assert "app" in client.inserts[-1]["payload"]["body"]
