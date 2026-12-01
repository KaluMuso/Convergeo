"""Regression: open-now vendor lookup for events uses ``organiser_vendor_id``.

``events`` has no ``vendor_id`` column (Sentry VERGEO5-API-4); selecting it made
PostgREST 400 and broke open-now enrichment for event hits.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

from app.services.search import SearchHit
from app.services.search.open_now import attach_open_now
from app.services.vendors.hours import LUSAKA_TZ

EVENT_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_ID = "22222222-2222-2222-2222-222222222222"
EVENT_COLUMNS = {"id", "slug", "organiser_vendor_id"}


class _Query:
    def __init__(self, table: str, columns: set[str]) -> None:
        self.table = table
        self.columns = columns
        self.selected: list[str] = []

    def select(self, cols: str) -> _Query:
        self.selected = [c.strip() for c in cols.split(",")]
        return self

    def in_(self, *_: Any) -> _Query:
        return self

    def eq(self, *_: Any) -> _Query:
        return self

    def execute(self) -> Any:
        unknown = set(self.selected) - self.columns
        if unknown:  # mimic PostgREST 400 on a missing column
            raise RuntimeError(f"column {self.table}.{sorted(unknown)[0]} does not exist")
        if self.table == "events":
            return SimpleNamespace(data=[{"id": EVENT_ID, "organiser_vendor_id": VENDOR_ID}])
        return SimpleNamespace(
            data=[
                {
                    "vendor_id": VENDOR_ID,
                    "status": "active",
                    "hours": {"mon": {"open": "00:00", "close": "23:59"}},
                }
            ]
        )


class _Client:
    def table(self, name: str) -> _Query:
        cols = EVENT_COLUMNS if name == "events" else {"vendor_id", "hours", "status"}
        return _Query(name, cols)


def test_event_hit_resolves_vendor_via_organiser_vendor_id() -> None:
    hit = SearchHit(
        id="h1",
        entity_kind="event",
        entity_id=EVENT_ID,
        title="Gig",
        rrf_score=0.1,
    )
    monday = datetime(2026, 11, 30, 12, 0, tzinfo=LUSAKA_TZ)
    out = attach_open_now(_Client(), [hit], now=monday)
    assert out[0].is_open_now is True
