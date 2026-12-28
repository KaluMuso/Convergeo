"""Undoing a phone confirmation and booking a courier must not race (real Postgres).

A booking used to check the confirmation before it took the order lock, so an undo in between
left a courier job on a cash order nobody had confirmed. The booking now checks again on the
locked row. These tests force each order of events, then race the real calls repeatedly.
"""

from __future__ import annotations

import threading
from collections.abc import Generator
from typing import Any

import psycopg
import pytest
from app.errors import AppError
from app.services.orders.cod_phone_calls import undo_cod_phone_confirm
from psycopg.rows import dict_row
from tests.rls.conftest import PgConn
from tests.test_cancel_vs_courier_dispatch_pg import (
    _create_dispatch,
    _in_thread,
    _open_jobs,
    _wait_until_blocked,
)
from tests.test_courier_dispatch import (  # noqa: F401  (fixtures)
    ADMIN_ID,
    _make_courier,
    _make_order,
    _set_flag,
    _sql_ok,
    db,
    db_url_env,
)


@pytest.fixture(autouse=True)
def _dispatch_flag(db: PgConn, db_url_env: None) -> Generator[None, None, None]:  # noqa: F811
    _set_flag(db, True)
    yield
    _set_flag(db, False)


class _Response:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Table:
    """The few PostgREST calls the undo makes, each run as its own committed statement."""

    def __init__(self, dsn: str, table: str) -> None:
        self._dsn, self._table = dsn, table
        self._head, self._tail, self._single = "", "", False
        self._where: list[str] = []
        self._set_params: list[Any] = []
        self._params: list[Any] = []

    def select(self, columns: str) -> _Table:
        self._head = f"SELECT {columns} FROM public.{self._table}"
        return self

    def update(self, values: dict[str, Any]) -> _Table:
        self._head = f"UPDATE public.{self._table} SET " + ", ".join(f"{c} = %s" for c in values)
        self._set_params = list(values.values())
        self._tail = " RETURNING *"
        return self

    def eq(self, column: str, value: Any) -> _Table:
        self._where.append(f"{column} = %s")
        self._params.append(value)
        return self

    def in_(self, column: str, values: list[str]) -> _Table:
        self._where.append(f"{column}::text = ANY(%s)")
        self._params.append(values)
        return self

    def is_(self, column: str, value: str) -> _Table:
        assert value == "null"
        self._where.append(f"{column} IS NULL")
        return self

    def limit(self, count: int) -> _Table:
        self._tail = f" LIMIT {count}"
        return self

    def maybe_single(self) -> _Table:
        self._single = True
        return self

    def execute(self) -> _Response:
        sql = f"{self._head} WHERE {' AND '.join(self._where)}{self._tail}"
        with psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row) as conn:
            rows = conn.execute(sql, [*self._set_params, *self._params]).fetchall()
        return _Response((rows[0] if rows else None) if self._single else rows)


class _Service:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    @property
    def client(self) -> _Service:
        return self

    def table(self, name: str) -> _Table:
        return _Table(self._dsn, name)


def _undo(db: PgConn, order_id: str) -> Any:  # noqa: F811
    return undo_cod_phone_confirm(
        _Service(db.dsn),
        order_id=order_id,
        actor_id=ADMIN_ID,
        actor_roles=frozenset({"superadmin"}),
    )


def _confirmed(db: PgConn, order_id: str) -> bool:  # noqa: F811
    query = f"SELECT cod_phone_confirmed_at IS NOT NULL FROM public.orders WHERE id = '{order_id}'"
    return _sql_ok(db, query)[0] == "t"


def _ready_order_and_courier(db: PgConn) -> tuple[str, str]:  # noqa: F811
    return _make_order(db, status="ready", cod=True), _make_courier(db)


def test_a_booking_waits_for_an_undo_and_is_then_refused(db: PgConn) -> None:  # noqa: F811
    order_id, courier_id = _ready_order_and_courier(db)
    with psycopg.connect(db.dsn) as holder:
        # The undo has written its change but not committed: the booking still reads "confirmed".
        holder.execute(
            "UPDATE public.orders SET cod_phone_confirmed_at = NULL, "
            "cod_phone_confirmed_by = NULL WHERE id = %s",
            (order_id,),
        )
        thread, box = _in_thread(lambda: _create_dispatch(order_id, courier_id))
        _wait_until_blocked(db, order_id, box)
        holder.commit()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.code == "cod_phone_confirm_required", box
    assert _open_jobs(db, order_id) == 0
    assert not _confirmed(db, order_id)


def test_an_undo_waits_for_a_booking_and_is_then_refused(db: PgConn) -> None:  # noqa: F811
    order_id, courier_id = _ready_order_and_courier(db)
    with psycopg.connect(db.dsn) as holder:
        holder.execute("SELECT id FROM public.orders WHERE id = %s FOR UPDATE", (order_id,))
        thread, box = _in_thread(lambda: _undo(db, order_id))
        _wait_until_blocked(db, order_id, box)
        holder.execute(
            "INSERT INTO public.dispatch_requests "
            "(order_id, courier_partner_id, status, created_by) VALUES (%s, %s, 'requested', %s)",
            (order_id, courier_id, ADMIN_ID),
        )
        holder.commit()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.code == "cod_phone_undo_courier_booked", box
    assert _open_jobs(db, order_id) == 1
    assert _confirmed(db, order_id)


@pytest.mark.parametrize("round_no", range(8))
def test_racing_calls_never_leave_a_job_on_an_unconfirmed_order(
    db: PgConn,  # noqa: F811
    round_no: int,
) -> None:
    order_id, courier_id = _ready_order_and_courier(db)
    go = threading.Barrier(2)

    def undo() -> Any:
        go.wait(timeout=10)
        return _undo(db, order_id)

    def book() -> Any:
        go.wait(timeout=10)
        return _create_dispatch(order_id, courier_id)

    undo_thread, undone = _in_thread(undo)
    book_thread, booked = _in_thread(book)
    undo_thread.join(timeout=30)
    book_thread.join(timeout=30)
    assert not undo_thread.is_alive() and not book_thread.is_alive()

    # Exactly one of the two wins, and the other is told why.
    if "error" in booked:
        assert booked["error"].code == "cod_phone_confirm_required", booked
        assert "error" not in undone, undone
        assert (_open_jobs(db, order_id), _confirmed(db, order_id)) == (0, False)
    else:
        assert undone["error"].code == "cod_phone_undo_courier_booked", undone
        assert (_open_jobs(db, order_id), _confirmed(db, order_id)) == (1, True)
