from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.routers import admin_whatsapp_outbox as module

ORDER_ID = "30303030-3030-3030-3030-303030303030"


class _FakeClient:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def table(self, name: str) -> Any:
        assert name == "notification_outbox"
        return _FakeQuery(self._rows)


class _FakeQuery:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._contains: dict[str, Any] | None = None
        self._ilike: str | None = None

    def select(self, *_columns: str) -> _FakeQuery:
        return self

    def contains(self, _column: str, value: dict[str, Any]) -> _FakeQuery:
        self._contains = value
        return self

    def ilike(self, _column: str, pattern: str) -> _FakeQuery:
        self._ilike = pattern
        return self

    def order(self, _column: str) -> _FakeQuery:
        return self

    def limit(self, _count: int) -> _FakeQuery:
        return self

    def execute(self) -> MagicMock:
        matched: list[dict[str, Any]] = []
        for row in self._rows:
            payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
            if self._contains is not None:
                if all(payload.get(k) == v for k, v in self._contains.items()):
                    matched.append(row)
            elif self._ilike is not None:
                needle = self._ilike.strip("%")
                if needle in str(row.get("dedupe_key", "")):
                    matched.append(row)
        return MagicMock(data=matched)


def _sample_rows() -> list[dict[str, Any]]:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC).isoformat()
    return [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "channel": "whatsapp",
            "template": "order_confirmed",
            "status": "failed",
            "attempts": 1,
            "dedupe_key": f"order_confirmed:{ORDER_ID}:whatsapp",
            "payload": {
                "order_id": ORDER_ID,
                "delivery_status": "failed",
            },
            "created_at": now,
            "updated_at": now,
        },
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "channel": "sms",
            "template": "order_confirmed",
            "status": "sent",
            "attempts": 1,
            "dedupe_key": f"order_confirmed:{ORDER_ID}:sms",
            "payload": {
                "order_id": ORDER_ID,
                "fallback": {
                    "from_channel": "whatsapp",
                    "to_channel": "sms",
                    "reason": "whatsapp_failed",
                    "detail": "whatsapp send failed",
                },
            },
            "created_at": now,
            "updated_at": now,
        },
    ]


def test_normalize_order_id_rejects_invalid() -> None:
    with pytest.raises(AppError) as exc:
        module._normalize_order_id("not-a-uuid")
    assert exc.value.http_status == 422


def test_list_order_outbox_returns_matching_rows() -> None:
    service = MagicMock()
    service.client = _FakeClient(_sample_rows())
    rows = module.list_order_outbox(service, order_id=ORDER_ID)
    assert len(rows) == 2
    channels = {row.channel for row in rows}
    assert channels == {"whatsapp", "sms"}
    whatsapp = next(row for row in rows if row.channel == "whatsapp")
    assert whatsapp.error_reason == "send_failed"
    sms = next(row for row in rows if row.channel == "sms")
    assert sms.error_reason == "whatsapp send failed"