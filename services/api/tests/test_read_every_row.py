"""Money and claim lists read every row, past the 1,000-row cap PostgREST puts on a reply."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

import pytest
from app.errors import AppError
from app.services.db_chunk import fetch_all_in, fetch_all_rows
from app.services.disputes.service import list_vendor_disputes
from app.services.events.cancellation import process_event_cancellation
from app.services.pilot_limits import (
    DAILY_PLATFORM_KEY,
    clear_pilot_limits_cache,
    enforce_pilot_limits,
)
from app.services.returns.lane1 import list_vendor_pending_returns

SERVER_CAP = 1000
MANY = 2300
VENDOR = "vendor-1"


class _Query:
    """The PostgREST behaviour that matters here: no reply is longer than the cap."""

    def __init__(self, db: _Db, table: str) -> None:
        self._db, self._table = db, table
        self._tests: list[Any] = []
        self._order: tuple[str, bool] | None = None
        self._limit = SERVER_CAP
        self._insert: dict[str, Any] | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def insert(self, row: dict[str, Any], **_k: Any) -> _Query:
        self._insert = row
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._tests.append(lambda row: row.get(column) == value)
        return self

    def neq(self, column: str, value: Any) -> _Query:
        self._tests.append(lambda row: row.get(column) != value)
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        assert len(values) <= 100, "a longer id list does not fit in the request address"
        wanted = set(values)
        self._tests.append(lambda row: row.get(column) in wanted)
        return self

    def gt(self, column: str, value: Any) -> _Query:
        self._tests.append(lambda row: row[column] > value)
        return self

    def gte(self, column: str, value: Any) -> _Query:
        self._tests.append(lambda row: row[column] >= value)
        return self

    def order(self, column: str, *, desc: bool = False) -> _Query:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> _Query:
        self._limit = min(count, SERVER_CAP)
        return self

    def maybe_single(self) -> _Query:
        return self

    def execute(self) -> Any:
        rows = self._db.rows.setdefault(self._table, [])
        if self._insert is not None:
            rows.append(self._insert)
            return SimpleNamespace(data=[self._insert])
        found = [row for row in rows if all(test(row) for test in self._tests)]
        if self._order is not None:
            column, desc = self._order
            found.sort(key=lambda row: row[column], reverse=desc)
        return SimpleNamespace(data=found[: self._limit])


class _Db:
    def __init__(self, **rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def table(self, name: str) -> _Query:
        return _Query(self, name)


def _ids(prefix: str, count: int = MANY) -> list[str]:
    return [f"{prefix}-{index:05d}" for index in range(count)]


@pytest.mark.parametrize("count", [0, 1, 499, 500, 501, 1000, 1001, MANY])
def test_every_row_comes_back_exactly_once(count: int) -> None:
    db = _Db(things=[{"id": row_id} for row_id in reversed(_ids("t", count))])
    rows = fetch_all_rows(lambda: db.table("things").select("id"))
    assert [row["id"] for row in rows] == _ids("t", count)


def test_a_query_without_an_end_is_refused_not_cut_short() -> None:
    db = _Db(things=[{"id": row_id} for row_id in _ids("t", 1500)])
    with patch("app.services.db_chunk.FETCH_ALL_MAX_ROWS", 2000):
        assert len(fetch_all_rows(lambda: db.table("things").select("id"))) == 1500
    with (
        patch("app.services.db_chunk.FETCH_ALL_MAX_ROWS", 1000),
        pytest.raises(RuntimeError, match="1000 rows or more"),
    ):
        fetch_all_rows(lambda: db.table("things").select("id"))


def test_a_row_removed_while_reading_does_not_hide_another() -> None:
    db = _Db(things=[{"id": row_id} for row_id in _ids("t", 1200)])
    calls = 0

    def build() -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            db.rows["things"].pop(0)
        return db.table("things").select("id")

    assert len({row["id"] for row in fetch_all_rows(build)}) == 1200


def test_one_chunk_of_ids_can_match_more_rows_than_the_cap() -> None:
    db = _Db(things=[{"id": row_id, "group": "g"} for row_id in _ids("t")])
    rows = fetch_all_in(["g"], lambda chunk: db.table("things").select("*").in_("group", chunk))
    assert len(rows) == MANY


def _event_db(count: int) -> _Db:
    items, orders, groups, buyers = (_ids(p, count) for p in ("item", "order", "group", "buyer"))
    return _Db(
        event_instances=[{"id": "inst", "event_id": "ev", "starts_at": "2027-01-01T18:00:00Z"}],
        order_item_tickets=[{"order_item_id": i, "instance_id": "inst"} for i in items],
        order_items=[{"id": i, "order_id": o} for i, o in zip(items, orders, strict=True)],
        orders=[
            {"id": o, "customer_id": b, "checkout_group_id": g}
            for o, b, g in zip(orders, buyers, groups, strict=True)
        ],
        payments=[{"id": f"pay-{g}", "checkout_group_id": g, "status": "success"} for g in groups],
        tickets=[
            {"id": f"tk-{b}", "instance_id": "inst", "holder_user_id": b, "status": "issued"}
            for b in buyers
        ],
    )


def test_a_cancelled_event_refunds_and_tells_every_buyer() -> None:
    db = _event_db(MANY)
    jobs: list[str] = []
    told: list[str] = []

    def enqueue(**kwargs: Any) -> bool:
        jobs.append(kwargs["order_id"])
        return True

    module = "app.services.events.cancellation"
    with (
        patch(f"{module}.organiser_cancel_refund_amount_ngwee", return_value=5_000),
        patch(f"{module}.enqueue_organiser_cancel_refund_job", side_effect=enqueue),
        patch(f"{module}.emit_event", side_effect=lambda _c, **k: told.append(k["recipient_id"])),
    ):
        result = process_event_cancellation(
            SimpleNamespace(client=db), event_id="ev", event_title="Jazz"
        )
    assert sorted(jobs) == _ids("order")
    assert sorted(told) == _ids("buyer")
    assert (result.orders_flagged, result.jobs_enqueued) == (MANY, MANY)


class _LostPage(_Db):
    """The second page of event dates fails, as when the connection drops while reading."""

    def table(self, name: str) -> _Query:
        query = super().table(name)
        if name == "event_instances":

            def gt(column: str, value: Any) -> _Query:
                raise ConnectionError("database connection lost")

            query.gt = gt  # type: ignore[method-assign]
        return query


def _many_dates_db() -> _Db:
    """One buyer, on the last of 2,300 dates. The first date in time is not the first by id."""
    db = _event_db(1)
    db.rows["event_instances"] = [
        {"id": i, "event_id": "ev", "starts_at": f"2028-01-01T{n:05d}"}
        for n, i in enumerate(_ids("inst"))
    ]
    db.rows["event_instances"][-1]["starts_at"] = "2027-01-01T18:00:00Z"
    db.rows["event_instances"].append(
        {"id": "a-other", "event_id": "another", "starts_at": "2026-01-01T18:00:00Z"}
    )
    last = _ids("inst")[-1]
    db.rows["order_item_tickets"][0]["instance_id"] = last
    db.rows["tickets"][0]["instance_id"] = last
    return db


def test_a_buyer_on_the_last_of_many_dates_is_refunded_once_even_after_a_lost_page() -> None:
    whole = _many_dates_db()
    broken = _LostPage(**whole.rows)
    jobs: set[tuple[str, str]] = set()
    told: list[dict[str, Any]] = []

    def enqueue(**kwargs: Any) -> bool:
        # The table's unique key: one organiser-cancel job per event and order.
        key = (kwargs["event_id"], kwargs["order_id"])
        new = key not in jobs
        jobs.add(key)
        return new

    def cancel(db: _Db) -> Any:
        return process_event_cancellation(
            SimpleNamespace(client=db), event_id="ev", event_title="Jazz"
        )

    module = "app.services.events.cancellation"
    with (
        patch(f"{module}.organiser_cancel_refund_amount_ngwee", return_value=5_000),
        patch(f"{module}.enqueue_organiser_cancel_refund_job", side_effect=enqueue),
        patch(f"{module}.emit_event", side_effect=lambda _c, **k: told.append(k)),
    ):
        # A list that is known to be cut short is never used as if it were complete.
        with pytest.raises(ConnectionError):
            cancel(broken)
        assert (jobs, told) == (set(), [])
        first, again = cancel(whole), cancel(whole)

    assert jobs == {("ev", "order-00000")}
    assert (first.jobs_enqueued, again.jobs_enqueued) == (1, 0)
    assert (first.orders_flagged, again.orders_flagged) == (1, 0)
    assert {t["recipient_id"] for t in told} == {"buyer-00000"}
    assert {t["payload"]["event_date"] for t in told} == {"01 Jan 2027, 18:00 UTC"}


def test_the_daily_platform_cap_counts_every_checkout() -> None:
    clear_pilot_limits_cache()
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    db = _Db(
        platform_config=[{"key": DAILY_PLATFORM_KEY, "value": MANY * 100}],
        checkout_groups=[
            {
                "id": g,
                "customer_id": f"c-{g}",
                "total_ngwee": 100,
                "status": "completed",
                "created_at": "2026-12-04T09:00:00+00:00",
            }
            for g in _ids("group")
        ],
        orders=[
            {"id": f"o-{g}", "checkout_group_id": g, "status": "placed"} for g in _ids("group")
        ],
    )
    try:
        with pytest.raises(AppError):
            enforce_pilot_limits(
                db, customer_id="me", checkout_group_id="new", total_ngwee=1, now=now
            )
    finally:
        clear_pilot_limits_cache()


def _shop_db() -> _Db:
    """The shop's one claim sits behind thousands of other rows."""
    others = _ids("a")
    return _Db(
        orders=[{"id": o, "vendor_id": VENDOR, "created_at": "2026-12-01"} for o in others]
        + [
            {"id": "z-order", "vendor_id": VENDOR, "created_at": "2026-12-20"},
            {"id": "z-other-shop", "vendor_id": "vendor-2", "created_at": "2026-12-20"},
        ],
        order_items=[{"id": f"i-{o}", "order_id": o, "qty": 1} for o in others]
        + [
            {"id": "z-item", "order_id": "z-order", "qty": 1, "title_snapshot": "Kettle"},
            {
                "id": "z-gift",
                "order_id": "z-order",
                "qty": 2,
                "title_snapshot": "Mug",
                "is_offer_gift": True,
                "offer_parent_item_id": "z-item",
                "list_unit_price_ngwee": 300,
            },
            {"id": "z-other-item", "order_id": "z-other-shop", "qty": 1},
        ],
        returns=[
            {"id": "r-mine", "order_item_id": "z-item", "status": "requested", "lane": 1},
            {"id": "r-other", "order_item_id": "z-other-item", "status": "requested", "lane": 1},
            {"id": "r-done", "order_item_id": "i-a-00001", "status": "completed", "lane": 1},
        ],
    )


def test_a_shop_sees_its_open_return_and_nobody_elses() -> None:
    with patch("app.services.returns.lane1._load_vendor_for_owner", return_value={"id": VENDOR}):
        pending = list_vendor_pending_returns(
            SimpleNamespace(client=_shop_db()), vendor_owner_id="owner"
        )
    assert [row["id"] for row in pending] == ["r-mine"]
    assert pending[0]["bundled_gifts"][0]["reference_value_ngwee"] == 600


def test_a_shop_sees_every_dispute_newest_first() -> None:
    db = _shop_db()
    base = {"opener_user_id": "buyer", "status": "open", "updated_at": "2026-12-21"}
    db.rows["disputes"] = [
        {**base, "id": "d-old", "order_id": "a-00000", "created_at": "2026-12-02"},
        {**base, "id": "d-new", "order_id": "z-order", "created_at": "2026-12-21"},
        {**base, "id": "d-other", "order_id": "z-other-shop", "created_at": "2026-12-22"},
    ]
    with patch("app.services.disputes.service._serialize_dispute", side_effect=lambda row: row):
        found = list_vendor_disputes(SimpleNamespace(client=db), vendor_id=VENDOR)
    assert [cast(dict[str, Any], row)["id"] for row in found] == ["d-new", "d-old"]
