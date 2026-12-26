"""Reads that must not stop at the database's 1,000-row cap, and ops alerts scoped to goods."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from app.routers.internal_n8n import _existing_dedupe_keys
from app.services.logistics import alerts


class _CappedTable:
    """Like PostgREST: returns at most 1,000 rows however much is asked for."""

    def __init__(self, keys: list[str]) -> None:
        self.keys = keys
        self.window = (0, 999)

    def select(self, *_: Any) -> _CappedTable:
        return self

    def like(self, *_: Any) -> _CappedTable:
        return self

    def order(self, *_: Any, **__: Any) -> _CappedTable:
        return self

    def limit(self, count: int) -> _CappedTable:
        self.window = (0, count - 1)
        return self

    def range(self, start: int, end: int) -> _CappedTable:
        self.window = (start, end)
        return self

    def execute(self) -> Any:
        start, end = self.window
        end = min(end, start + 999)
        return SimpleNamespace(data=[{"dedupe_key": k} for k in self.keys[start : end + 1]])


class _Raw:
    def __init__(self, keys: list[str]) -> None:
        self.keys = keys

    def table(self, _name: str) -> _CappedTable:
        return _CappedTable(self.keys)


class _Client:
    def __init__(self, keys: list[str]) -> None:
        self.client = _Raw(keys)


def test_existing_dedupe_keys_reads_past_one_thousand_rows() -> None:
    keys = [f"review_request:{i:05d}" for i in range(2500)]
    assert _existing_dedupe_keys(_Client(keys), event_type="review_request") == set(keys)


def test_existing_dedupe_keys_small_set_and_empty() -> None:
    assert _existing_dedupe_keys(_Client([]), event_type="x") == set()
    assert _existing_dedupe_keys(_Client(["x:1"]), event_type="x") == {"x:1"}


def test_unconfirmed_alert_lists_goods_orders_only() -> None:
    with (
        patch.object(alerts, "_config_minutes", return_value=120),
        patch.object(alerts, "json_rows", return_value=[]) as rows,
    ):
        alerts.list_unconfirmed_vendor_orders()
    sql = rows.call_args.args[0]
    assert "o.order_lane = 'goods'" in sql
    for kind in ("ticket", "service_deposit", "service_balance"):
        assert f"'{kind}'" in sql
