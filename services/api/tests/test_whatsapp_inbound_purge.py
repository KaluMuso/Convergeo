from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from app.services.whatsapp_inbound import RETENTION_DAYS, purge_old_inbound_messages

NOW = datetime(2026, 12, 23, 4, 0, tzinfo=UTC)


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._cutoff: str | None = None
        self._deleting = False
        self._keep_prefix: str | None = None

    @property
    def not_(self) -> _Query:
        self._negate = True
        return self

    def like(self, column: str, pattern: str) -> _Query:
        assert column == "message_type" and getattr(self, "_negate", False)
        assert pattern.endswith("%")
        self._keep_prefix = pattern[:-1]
        return self

    def delete(self) -> _Query:
        self._deleting = True
        return self

    def lt(self, column: str, value: str) -> _Query:
        assert column == "received_at"
        self._cutoff = value
        return self

    def execute(self) -> SimpleNamespace:
        assert self._deleting and self._cutoff is not None
        prefix = self._keep_prefix

        def is_gone(row: dict[str, Any]) -> bool:
            if prefix is not None and str(row.get("message_type", "")).startswith(prefix):
                return False
            return row["received_at"] < self._cutoff  # type: ignore[operator]

        gone = [r for r in self._rows if is_gone(r)]
        self._rows[:] = [r for r in self._rows if not is_gone(r)]
        return SimpleNamespace(data=gone)


class _Client:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def table(self, name: str) -> _Query:
        assert name == "whatsapp_inbound_messages"
        return _Query(self.rows)


def _row(age_days: float) -> dict[str, Any]:
    return {"received_at": (NOW - timedelta(days=age_days)).isoformat()}


def test_purge_deletes_only_messages_older_than_90_days() -> None:
    rows = [_row(1), _row(89), _row(91), _row(400)]
    client = _Client(rows)

    deleted = purge_old_inbound_messages(client, now=NOW)

    assert RETENTION_DAYS == 90
    assert deleted == 2
    assert len(rows) == 2
    assert all(datetime.fromisoformat(r["received_at"]) >= NOW - timedelta(days=90) for r in rows)


def test_purge_with_nothing_old_deletes_nothing() -> None:
    rows = [_row(0), _row(30)]
    assert purge_old_inbound_messages(_Client(rows), now=NOW) == 0
    assert len(rows) == 2


def test_purge_keeps_the_stop_and_start_history() -> None:
    rows = [
        {**_row(400), "message_type": "text"},
        {**_row(400), "message_type": "consent_stop"},
        {**_row(400), "message_type": "consent_start"},
    ]
    assert purge_old_inbound_messages(_Client(rows), now=NOW) == 1
    assert [r["message_type"] for r in rows] == ["consent_stop", "consent_start"]
