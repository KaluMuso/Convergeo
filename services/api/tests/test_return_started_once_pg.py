"""One order item has at most one open return, also when two are started at once (real Postgres).

Each test holds the item's row lock until both requests have passed their first check and
wait for it, so both really are under way at the same moment.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import psycopg
import pytest
from app.errors import AppError
from app.routers import order_confirmation
from app.services.returns import lane1, lane2
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from tests.rls.conftest import PgConn
from tests.test_cancel_vs_courier_dispatch_pg import _in_thread
from tests.test_courier_dispatch import (  # noqa: F401  (fixtures)
    CUSTOMER_ID,
    _make_order,
    _sql_ok,
    db,
    db_url_env,
)

Box = dict[str, Any]


def _as_json(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """PostgREST answers in JSON, so ids and times arrive as text."""
    for row in rows:
        for key, value in row.items():
            if isinstance(value, datetime):
                row[key] = value.isoformat()
            elif isinstance(value, uuid.UUID):
                row[key] = str(value)
    return rows


class _Query:
    """One PostgREST call, answered from the test database on its own connection."""

    def __init__(self, dsn: str, table: str) -> None:
        self._dsn, self._table = dsn, sql.Identifier("public", table)
        self._where: list[tuple[str, list[Any]]] = []
        self._newest: str | None = None
        self._single = False
        self._new: dict[str, Any] | None = None

    def select(self, _columns: str) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        return self.in_(column, [value])

    def in_(self, column: str, values: list[Any]) -> _Query:
        self._where.append((column, [str(value) for value in values]))
        return self

    def order(self, column: str, *, desc: bool) -> _Query:
        assert desc
        self._newest = column
        return self

    def limit(self, _count: int) -> _Query:
        return self

    def maybe_single(self) -> _Query:
        self._single = True
        return self

    def insert(self, row: dict[str, Any]) -> _Query:
        self._new = row
        return self

    def execute(self) -> SimpleNamespace:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            if self._new is not None:
                values = [Jsonb(v) if isinstance(v, dict) else v for v in self._new.values()]
                query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
                    self._table,
                    sql.SQL(", ").join(map(sql.Identifier, self._new)),
                    sql.SQL(", ").join(sql.Placeholder() * len(values)),
                )
                return SimpleNamespace(data=_as_json(conn.execute(query, values).fetchall()))
            query = sql.SQL("SELECT * FROM {}").format(self._table)
            if self._where:
                tests = [
                    sql.SQL("{}::text = ANY(%s)").format(sql.Identifier(column))
                    for column, _ in self._where
                ]
                query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(tests)
            if self._newest:
                query += sql.SQL(" ORDER BY {} DESC").format(sql.Identifier(self._newest))
            rows = _as_json(conn.execute(query, [v for _, v in self._where]).fetchall())
        return SimpleNamespace(data=(rows[0] if rows else None) if self._single else rows)


class _Service:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self.client = self

    def table(self, name: str) -> _Query:
        return _Query(self._dsn, name)


@pytest.fixture
def shop_notices(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The return ids the shop is told about."""
    told: list[str] = []
    monkeypatch.setattr(
        lane1, "_notify_vendor", lambda _service, *, return_id, **_: told.append(return_id)
    )
    return told


@pytest.fixture
def refunds(monkeypatch: pytest.MonkeyPatch) -> Generator[list[str], None, None]:
    """The return ids a change-of-mind refund is sent for. No money code runs."""
    sent: list[str] = []

    def execute(**call: Any) -> Any:
        sent.append(call["idempotency_key"].removeprefix("return-"))
        return MagicMock(amount_ngwee=call["item_ngwee_override"])

    monkeypatch.setenv("PAYOUTS_ENABLED", "true")
    monkeypatch.setattr(
        lane2, "check_eligibility", lambda *_a, **_k: lane2.Lane2Eligibility(eligible=True)
    )
    monkeypatch.setattr(lane2, "load_restocking_fee_bps", lambda *_a: 1000)
    monkeypatch.setattr(lane2, "_net_item_ngwee", lambda *_a, item_ngwee, **_k: item_ngwee)
    monkeypatch.setattr(
        lane2, "load_verified_refund_destination", lambda *_a, **_k: ("+260970000000", "airtel")
    )
    monkeypatch.setattr(lane2, "execute_refund", execute)
    yield sent


def _delivered_order(db: PgConn) -> tuple[str, list[str]]:  # noqa: F811
    """A delivered order with two items: two phones on one line, and one phone case."""
    order_id = _make_order(db, status="delivered", cod=False)
    delivered = (datetime.now(tz=UTC) - timedelta(hours=1)).isoformat()
    _sql_ok(
        db,
        "INSERT INTO public.order_events (order_id, from_status, to_status, created_at) "
        f"VALUES ('{order_id}', 'shipped', 'delivered', '{delivered}') RETURNING id",
    )
    items = _sql_ok(
        db,
        f"SELECT id FROM public.order_items WHERE order_id = '{order_id}' ORDER BY qty DESC",
    )
    assert len(items) == 2
    return order_id, items


def _photo(order_id: str) -> str:
    return f"orders/{CUSTOMER_ID}/{order_id}/it's-broken.jpg"


def _faulty(db: PgConn, order_id: str, item_id: str) -> dict[str, Any]:  # noqa: F811
    return lane1.create_lane1_return(
        _Service(db.dsn),
        order_item_id=item_id,
        customer_id=CUSTOMER_ID,
        evidence_paths=[_photo(order_id)],
    )


def _changed_mind(db: PgConn, item_id: str) -> Any:  # noqa: F811
    return lane2.create_lane2_return(
        _Service(db.dsn), order_item_id=item_id, customer_id=CUSTOMER_ID, unused_declared=True
    )


def _returns(db: PgConn, item_id: str) -> list[str]:  # noqa: F811
    return _sql_ok(
        db, f"SELECT id FROM public.returns WHERE order_item_id = '{item_id}' ORDER BY id"
    )


def _both_at_once(db: PgConn, item_id: str, calls: list[Callable[[], Any]]) -> list[Box]:  # noqa: F811
    with psycopg.connect(db.dsn) as holder:
        holder.execute("SELECT id FROM public.order_items WHERE id = %s FOR UPDATE", (item_id,))
        started = [_in_thread(call) for call in calls]
        for _ in range(400):
            waiting = _sql_ok(
                db,
                "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                "AND state = 'active' AND datname = current_database()",
            )[0]
            if int(waiting) >= len(calls):
                break
            time.sleep(0.05)
        else:
            raise AssertionError(f"every request should wait for the item: {started}")
        holder.commit()
    for thread, _box in started:
        thread.join(timeout=20)
        assert not thread.is_alive()
    return [box for _thread, box in started]


def _one_started_one_refused(boxes: list[Box]) -> tuple[Any, AppError]:
    results = [box["result"] for box in boxes if "result" in box]
    errors = [box["error"] for box in boxes if "error" in box]
    assert len(results) == 1 and len(errors) == 1, boxes
    assert isinstance(errors[0], AppError) and errors[0].http_status == 409, boxes
    return results[0], errors[0]


def test_two_faulty_returns_at_once_start_one(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    boxes = _both_at_once(db, item_id, [lambda: _faulty(db, order_id, item_id)] * 2)
    row, _refused = _one_started_one_refused(boxes)
    assert _returns(db, item_id) == [row["id"]]
    assert shop_notices == [row["id"]]


def test_two_changes_of_mind_at_once_refund_once(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    refunds: list[str],
) -> None:
    _order_id, (item_id, _) = _delivered_order(db)
    boxes = _both_at_once(db, item_id, [lambda: _changed_mind(db, item_id)] * 2)
    record, refused = _one_started_one_refused(boxes)
    assert refused.code == "return_already_filed"
    assert _returns(db, item_id) == [record.return_id]
    assert refunds == [record.return_id]


def test_a_faulty_return_and_a_change_of_mind_at_once_start_one(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    calls = [lambda: _faulty(db, order_id, item_id), lambda: _changed_mind(db, item_id)]
    _one_started_one_refused(_both_at_once(db, item_id, calls))
    started = _returns(db, item_id)
    assert len(started) == 1
    assert shop_notices + refunds == started


def test_two_problem_reports_at_once_start_one_return_and_the_other_reaches_support(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    to_support: list[dict[str, Any]] = []
    monkeypatch.setattr(
        order_confirmation, "_item_line", lambda _service, _order, _item, why: f"Item ({why})"
    )
    monkeypatch.setattr(
        order_confirmation, "queue_support_request", lambda **call: to_support.append(call)
    )

    def report() -> Any:
        return asyncio.run(
            order_confirmation.report_problem(
                order_id,
                order_confirmation.ReportProblemRequest(
                    category="faulty",
                    description="The screen does not work",
                    evidence_paths=[_photo(order_id)],
                    order_item_id=item_id,
                ),
                SimpleNamespace(id=CUSTOMER_ID),  # type: ignore[arg-type]
                _Service(db.dsn),
            )
        )

    boxes = _both_at_once(db, item_id, [report, report])
    assert all("error" not in box for box in boxes), boxes
    answers = {box["result"].route: box["result"] for box in boxes}
    assert set(answers) == {"lane1", "support"}
    assert _returns(db, item_id) == [answers["lane1"].return_id] == shop_notices
    assert len(to_support) == 1
    assert order_confirmation.REASON_RETURN_OPEN in to_support[0]["description"]


def test_two_items_of_one_order_can_be_returned_at_once(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
) -> None:
    order_id, (phones, case) = _delivered_order(db)
    with psycopg.connect(db.dsn) as holder:
        # A return being started on the phones holds up only the phones.
        holder.execute("SELECT id FROM public.order_items WHERE id = %s FOR UPDATE", (phones,))
        thread, box = _in_thread(lambda: _faulty(db, order_id, case))
        thread.join(timeout=20)
        assert not thread.is_alive() and "error" not in box, box
    _faulty(db, order_id, phones)
    assert len(_returns(db, phones)) == len(_returns(db, case)) == 1
    assert len(shop_notices) == 2


def test_a_return_covers_every_piece_of_its_line_so_a_second_one_is_refused(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
) -> None:
    order_id, (phones, _) = _delivered_order(db)
    row = _faulty(db, order_id, phones)
    assert row["fee_breakdown"]["item_ngwee"] == 2 * 45_000
    with pytest.raises(AppError) as refused:
        _faulty(db, order_id, phones)
    assert refused.value.http_status == 409
    assert _returns(db, phones) == [row["id"]] == shop_notices


def test_the_started_return_is_saved_and_answered_in_full(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    row = _faulty(db, order_id, item_id)
    saved = _Service(db.dsn).table("returns").eq("id", row["id"]).execute().data
    assert len(saved) == 1
    for answer in (row, saved[0]):
        assert str(answer["order_item_id"]) == item_id
        assert (answer["lane"], answer["status"]) == (1, "requested")
        assert answer["evidence_paths"] == [_photo(order_id)]
        assert answer["fee_breakdown"]["return_shipping_charged_to"] == "vendor"


@pytest.mark.parametrize(
    ("earlier", "starts"),
    [("requested", False), ("approved", False), ("completed", False), ("rejected", True)],
)
def test_only_a_refused_return_lets_a_new_one_start(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    earlier: str,
    starts: bool,
) -> None:
    """The earlier return is saved while the new request already waits for the item."""
    order_id, (item_id, _) = _delivered_order(db)
    earlier_id = str(uuid.uuid4())
    with psycopg.connect(db.dsn) as holder:
        holder.execute("SELECT id FROM public.order_items WHERE id = %s FOR UPDATE", (item_id,))
        holder.execute(
            "INSERT INTO public.returns (id, order_item_id, lane, status) VALUES (%s, %s, 1, %s)",
            (earlier_id, item_id, earlier),
        )
        thread, box = _in_thread(lambda: _faulty(db, order_id, item_id))
        thread.join(timeout=1)
        assert thread.is_alive(), box
        holder.commit()
    thread.join(timeout=20)
    assert not thread.is_alive()
    assert ("result" in box) is starts, box
    assert len(_returns(db, item_id)) == (2 if starts else 1)


# --- An item in an open dispute cannot be returned again (refunded twice) -------------------


def _contest(db: PgConn, order_id: str, item_id: str) -> str:  # noqa: F811
    """The shop refuses a faulty return and the buyer contests it: rejected plus an open dispute."""
    row = _faulty(db, order_id, item_id)
    _sql_ok(
        db, f"UPDATE public.returns SET status = 'rejected' WHERE id = '{row['id']}' RETURNING id"
    )
    _sql_ok(
        db,
        "INSERT INTO public.disputes (order_id, opener_user_id, status) "
        f"VALUES ('{order_id}', '{CUSTOMER_ID}', 'open') RETURNING id",
    )
    return str(row["id"])


def _set_dispute(db: PgConn, order_id: str, status: str) -> None:  # noqa: F811
    _sql_ok(
        db,
        f"UPDATE public.disputes SET status = '{status}' "
        f"WHERE order_id = '{order_id}' RETURNING id",
    )


def test_a_contested_item_cannot_be_returned_for_a_refund_while_the_dispute_is_open(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    _contest(db, order_id, item_id)
    with pytest.raises(AppError) as refused:
        _changed_mind(db, item_id)
    assert (refused.value.code, refused.value.http_status) == ("return_item_in_dispute", 409)
    assert "dispute" in refused.value.message
    assert refunds == []  # nothing was refunded for the item


def test_the_same_holds_for_a_faulty_return_on_a_contested_item(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    _contest(db, order_id, item_id)
    with pytest.raises(AppError) as refused:
        _faulty(db, order_id, item_id)
    assert refused.value.code == "return_item_in_dispute"


def test_another_item_of_the_order_can_still_be_returned_during_the_dispute(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    order_id, (contested, other) = _delivered_order(db)
    _contest(db, order_id, contested)
    record = _changed_mind(db, other)
    assert refunds == [record.return_id]


@pytest.mark.parametrize("ended", ["resolved_release", "rejected"])
def test_a_dispute_that_ended_without_a_refund_no_longer_blocks_the_item(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
    ended: str,
) -> None:
    order_id, (item_id, _) = _delivered_order(db)
    _contest(db, order_id, item_id)
    _set_dispute(db, order_id, ended)
    record = _changed_mind(db, item_id)
    assert refunds == [record.return_id]


@pytest.mark.parametrize("ended", ["resolved_refund", "resolved_partial"])
def test_a_dispute_that_ended_with_a_refund_keeps_blocking_the_item(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
    ended: str,
) -> None:
    """The dispute may have paid for the item: a return must not pay it a second time."""
    order_id, (item_id, other) = _delivered_order(db)
    _contest(db, order_id, item_id)
    _set_dispute(db, order_id, ended)
    with pytest.raises(AppError) as refused:
        _changed_mind(db, item_id)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []
    if ended == "resolved_partial":  # a partial refund is about the contested item only
        assert _changed_mind(db, other).return_id in refunds


def test_a_dispute_on_the_order_itself_blocks_every_item_of_it(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    refunds: list[str],
) -> None:
    """No item has a refused return: nobody can say which item the dispute is about."""
    order_id, (first, second) = _delivered_order(db)
    _sql_ok(
        db,
        "INSERT INTO public.disputes (order_id, opener_user_id, status) "
        f"VALUES ('{order_id}', '{CUSTOMER_ID}', 'open') RETURNING id",
    )
    for item in (first, second):
        with pytest.raises(AppError) as refused:
            _changed_mind(db, item)
        assert refused.value.code == "return_item_in_dispute"
    assert refunds == []


def test_an_item_that_already_has_a_return_still_answers_already_filed(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    refunds: list[str],
) -> None:
    order_id, (item_id, other) = _delivered_order(db)
    _changed_mind(db, item_id)
    _sql_ok(
        db,
        "INSERT INTO public.disputes (order_id, opener_user_id, status) "
        f"VALUES ('{order_id}', '{CUSTOMER_ID}', 'open') RETURNING id",
    )
    with pytest.raises(AppError) as refused:
        _changed_mind(db, item_id)
    assert refused.value.code == "return_already_filed"


def test_after_a_full_refund_no_item_of_the_order_can_be_returned(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    """A full refund paid the whole order; closing an unanswered return must not reopen it."""
    order_id, (contested, other) = _delivered_order(db)
    _contest(db, order_id, contested)
    _set_dispute(db, order_id, "resolved_refund")
    with pytest.raises(AppError) as refused:
        _changed_mind(db, other)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []


def _order_dispute(db: PgConn, order_id: str) -> None:  # noqa: F811
    _sql_ok(
        db,
        "INSERT INTO public.disputes (order_id, opener_user_id, status) "
        f"VALUES ('{order_id}', '{CUSTOMER_ID}', 'open') RETURNING id",
    )


def test_a_failed_change_of_mind_does_not_turn_an_order_dispute_into_an_item_dispute(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    refunds: list[str],
) -> None:
    order_id, (first, second) = _delivered_order(db)
    row = _changed_mind(db, first)
    _sql_ok(
        db,
        f"UPDATE public.returns SET status = 'rejected' WHERE id = '{row.return_id}' RETURNING id",
    )
    refunds.clear()
    _order_dispute(db, order_id)
    with pytest.raises(AppError) as refused:
        _changed_mind(db, second)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []


def test_a_refusal_made_after_an_order_dispute_opened_does_not_free_the_other_items(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    order_id, (first, second) = _delivered_order(db)
    row = _faulty(db, order_id, first)
    _order_dispute(db, order_id)
    _sql_ok(
        db, f"UPDATE public.returns SET status = 'rejected' WHERE id = '{row['id']}' RETURNING id"
    )
    with pytest.raises(AppError) as refused:
        _changed_mind(db, second)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []


def test_an_old_refusal_covered_by_an_earlier_dispute_does_not_narrow_a_later_order_dispute(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    order_id, (first, second) = _delivered_order(db)
    _contest(db, order_id, first)
    _set_dispute(db, order_id, "resolved_release")
    _order_dispute(db, order_id)
    with pytest.raises(AppError) as refused:
        _changed_mind(db, second)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []


def test_a_failed_change_of_mind_on_another_item_does_not_make_it_part_of_the_dispute(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    """Item A is contested. Item B's own refund attempt fails, which rejects its return so the
    buyer can retry: B was never contested, so the retry must not be refused."""
    order_id, (contested, other) = _delivered_order(db)
    _contest(db, order_id, contested)
    failed = _changed_mind(db, other)
    _sql_ok(
        db,
        "UPDATE public.returns SET status = 'rejected' "
        f"WHERE id = '{failed.return_id}' RETURNING id",
    )
    refunds.clear()
    assert _changed_mind(db, other).return_id in refunds


def test_a_shop_refusal_on_another_item_after_the_dispute_opened_keeps_that_item_blocked(
    db: PgConn,  # noqa: F811
    db_url_env: None,  # noqa: F811
    shop_notices: list[str],
    refunds: list[str],
) -> None:
    """Item A is contested. The shop then refuses a faulty return on B; the buyer's contest of
    that refusal opens its own dispute in a later step, so until then B is already blocked."""
    order_id, (contested, other) = _delivered_order(db)
    _contest(db, order_id, contested)
    row = _faulty(db, order_id, other)
    _sql_ok(
        db, f"UPDATE public.returns SET status = 'rejected' WHERE id = '{row['id']}' RETURNING id"
    )
    with pytest.raises(AppError) as refused:
        _changed_mind(db, other)
    assert refused.value.code == "return_item_in_dispute"
    assert refunds == []
