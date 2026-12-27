"""A small in-memory stand-in for the PostgREST client, for router tests."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

Row = dict[str, Any]

# PostgREST never returns more than this, whatever was asked for.
MAX_ROWS = 1000


class MemoryQuery:
    def __init__(self, rows: list[Row]) -> None:
        self._rows = rows
        self._tests: list[Callable[[Row], bool]] = []
        self._op = "select"
        self._payload: Any = None
        self._conflict: tuple[str, ...] = ()
        self._order: list[tuple[str, bool]] = []
        self._window: tuple[int, int] = (0, MAX_ROWS - 1)
        self._single = False

    def select(self, _columns: str = "*", **_kwargs: Any) -> MemoryQuery:
        return self

    def eq(self, column: str, value: Any) -> MemoryQuery:
        self._tests.append(lambda row: row.get(column) == value)
        return self

    def neq(self, column: str, value: Any) -> MemoryQuery:
        self._tests.append(lambda row: row.get(column) != value)
        return self

    def is_(self, column: str, _null: str) -> MemoryQuery:
        self._tests.append(lambda row: row.get(column) is None)
        return self

    def in_(self, column: str, values: Any) -> MemoryQuery:
        wanted = set(values)
        self._tests.append(lambda row: row.get(column) in wanted)
        return self

    def order(self, column: str, *, desc: bool = False) -> MemoryQuery:
        self._order.append((column, desc))
        return self

    def limit(self, count: int) -> MemoryQuery:
        self._window = (0, count - 1)
        return self

    def range(self, start: int, end: int) -> MemoryQuery:
        self._window = (start, end)
        return self

    def maybe_single(self) -> MemoryQuery:
        self._single = True
        return self

    def _write(self, op: str, payload: Any = None) -> MemoryQuery:
        self._op, self._payload = op, payload
        return self

    def insert(self, payload: Any) -> MemoryQuery:
        return self._write("insert", payload)

    def update(self, payload: Row) -> MemoryQuery:
        return self._write("update", payload)

    def delete(self) -> MemoryQuery:
        return self._write("delete")

    def upsert(self, payload: Any, *, on_conflict: str) -> MemoryQuery:
        self._conflict = tuple(on_conflict.split(","))
        return self._write("upsert", payload)

    def execute(self) -> Any:
        matched = [row for row in self._rows if all(test(row) for test in self._tests)]
        if self._op in {"insert", "upsert"}:
            payloads = self._payload if isinstance(self._payload, list) else [self._payload]
            return SimpleNamespace(data=[self._put(dict(p)) for p in payloads], count=None)
        if self._op == "update":
            for row in matched:
                row.update(self._payload)
            return SimpleNamespace(data=[dict(row) for row in matched], count=len(matched))
        if self._op == "delete":
            self._rows[:] = [row for row in self._rows if row not in matched]
            return SimpleNamespace(data=matched, count=len(matched))
        for column, desc in reversed(self._order):
            matched.sort(key=lambda row, c=column: str(row.get(c) or ""), reverse=desc)  # type: ignore[misc]
        if self._single:
            assert len(matched) < 2, "maybe_single() matched several rows"
            return SimpleNamespace(data=dict(matched[0]) if matched else None, count=len(matched))
        start, end = self._window
        page = matched[start : end + 1][:MAX_ROWS]
        return SimpleNamespace(data=[dict(row) for row in page], count=len(matched))

    def _put(self, payload: Row) -> Row:
        if self._op == "upsert":
            for row in self._rows:
                if all(row.get(key) == payload.get(key) for key in self._conflict):
                    row.update(payload)
                    return dict(row)
        payload.setdefault("id", str(uuid.uuid4()))
        self._rows.append(payload)
        return dict(payload)


class MemoryDb:
    """``MemoryDb().client.table(name)``; seed or read rows through ``db[name]``."""

    def __init__(self) -> None:
        self.tables: dict[str, list[Row]] = {}
        self.client = self

    def __getitem__(self, name: str) -> list[Row]:
        return self.tables.setdefault(name, [])

    def table(self, name: str) -> MemoryQuery:
        return MemoryQuery(self[name])
