"""stock_context reports whether the vendor has an active shop location (#1258)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.services.inventory.adjustment import stock_context


class _Query:
    def __init__(self, tables: dict[str, list[dict[str, Any]]], name: str) -> None:
        self._rows = tables[name]
        self._filters: dict[str, Any] = {}

    def select(self, *_args: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters[column] = value
        return self

    def limit(self, _n: int) -> _Query:
        return self

    def execute(self) -> SimpleNamespace:
        rows = [r for r in self._rows if all(r.get(k) == v for k, v in self._filters.items())]
        return SimpleNamespace(data=rows)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables

    def table(self, name: str) -> _Query:
        return _Query(self._tables, name)


def _service(locations: list[dict[str, Any]]) -> Any:
    tables = {"listing_location_stock": [], "vendor_locations": locations}
    return SimpleNamespace(client=_Client(tables))


LISTING = {"id": "l1", "stock_mode": "tracked", "stock_qty": 5}


def test_no_location_reports_false() -> None:
    result = stock_context(_service([]), LISTING, "v1")
    assert result["has_active_location"] is False
    assert result["branch_tracked"] is False


def test_other_vendors_location_does_not_count() -> None:
    other = [{"id": "x", "vendor_id": "v2", "status": "active"}]
    assert stock_context(_service(other), LISTING, "v1")["has_active_location"] is False


def test_inactive_location_does_not_count() -> None:
    inactive = [{"id": "x", "vendor_id": "v1", "status": "inactive"}]
    assert stock_context(_service(inactive), LISTING, "v1")["has_active_location"] is False


def test_active_location_reports_true() -> None:
    active = [{"id": "x", "vendor_id": "v1", "status": "active"}]
    assert stock_context(_service(active), LISTING, "v1")["has_active_location"] is True
