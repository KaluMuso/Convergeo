"""Undoing the phone confirmation of a cash order is one step on the locked order (real Postgres).

A courier booking and a sent order take the same row lock, so an undo that waited for one of
them sees what it saved and leaves the confirmation alone.
"""

from __future__ import annotations

import time
from collections.abc import Generator
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from app.errors import AppError
from app.services.orders.cod_phone_calls import undo_cod_phone_confirm
from psycopg.rows import dict_row
from tests.rls.conftest import PgConn
from tests.test_cancel_vs_courier_dispatch_pg import (
    _in_thread,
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


class _Orders:
    """The one PostgREST read the undo makes before its locked step."""

    def __init__(self, dsn: str) -> None:
        self._dsn, self._columns, self._id = dsn, "", ""

    @property
    def client(self) -> _Orders:
        return self

    def table(self, name: str) -> _Orders:
        assert name == "orders"
        return self

    def select(self, columns: str) -> _Orders:
        self._columns = columns
        return self

    def eq(self, column: str, value: str) -> _Orders:
        assert column == "id"
        self._id = value
        return self

    def maybe_single(self) -> _Orders:
        return self

    def execute(self) -> SimpleNamespace:
        query = f"SELECT {self._columns} FROM public.orders WHERE id = %s"
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            row = conn.execute(query, (self._id,)).fetchone()
        # PostgREST answers in JSON, so the time arrives as text.
        if row and row["cod_phone_confirmed_at"]:
            row["cod_phone_confirmed_at"] = row["cod_phone_confirmed_at"].isoformat()
        return SimpleNamespace(data=row)


def _undo(db: PgConn, order_id: str) -> Any:  # noqa: F811
    return undo_cod_phone_confirm(
        _Orders(db.dsn),
        order_id=order_id,
        actor_id=ADMIN_ID,
        actor_roles=frozenset({"admin", "superadmin"}),
        request_id="req-o'1",
    )


def _undo_lines(db: PgConn, order_id: str) -> list[dict[str, Any]]:  # noqa: F811
    with psycopg.connect(db.dsn, row_factory=dict_row) as conn:
        return conn.execute(
            "SELECT * FROM public.audit_log WHERE entity_type = 'order' AND entity_id = %s "
            "AND action = 'admin.cod.undo_confirm_phone'",
            (order_id,),
        ).fetchall()


def _confirmed(db: PgConn, order_id: str) -> bool:  # noqa: F811
    query = f"SELECT cod_phone_confirmed_at IS NOT NULL FROM public.orders WHERE id = '{order_id}'"
    return _sql_ok(db, query)[0] == "t"


def _ready_order_and_courier(db: PgConn) -> tuple[str, str]:  # noqa: F811
    return _make_order(db, status="ready", cod=True), _make_courier(db)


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
    assert _confirmed(db, order_id)
    assert _undo_lines(db, order_id) == []


def test_an_undo_waits_for_an_order_being_sent_and_is_then_refused(
    db: PgConn,  # noqa: F811
) -> None:
    order_id, _ = _ready_order_and_courier(db)
    with psycopg.connect(db.dsn) as holder:
        holder.execute("UPDATE public.orders SET status = 'shipped' WHERE id = %s", (order_id,))
        thread, box = _in_thread(lambda: _undo(db, order_id))
        _wait_until_blocked(db, order_id, box)
        holder.commit()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.code == "cod_phone_call_too_late", box
    assert _confirmed(db, order_id)
    assert _undo_lines(db, order_id) == []


FIRST_CALL = "2026-12-01 10:00:00.123456+00"


def _confirm_at(db: PgConn, order_id: str, moment: str) -> None:  # noqa: F811
    _sql_ok(
        db,
        f"UPDATE public.orders SET cod_phone_confirmed_at = '{moment}', "
        f"cod_phone_confirmed_by = '{ADMIN_ID}' WHERE id = '{order_id}' RETURNING id",
    )


@pytest.mark.parametrize("second_call", ["2026-12-01 10:00:00.123457+00", "2026-12-01 11:00:00+00"])
def test_a_late_undo_leaves_a_newer_confirmation_alone(
    db: PgConn,  # noqa: F811
    second_call: str,
) -> None:
    """The undo read the first confirmation. Then it was undone and confirmed again."""
    order_id, _ = _ready_order_and_courier(db)
    _confirm_at(db, order_id, FIRST_CALL)
    with psycopg.connect(db.dsn) as holder:
        holder.execute("SELECT id FROM public.orders WHERE id = %s FOR UPDATE", (order_id,))
        thread, box = _in_thread(lambda: _undo(db, order_id))
        _wait_until_blocked(db, order_id, box)
        holder.execute(
            "UPDATE public.orders SET cod_phone_confirmed_at = %s WHERE id = %s",
            (second_call, order_id),
        )
        holder.commit()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.code == "cod_phone_confirmed_again", box
    assert _undo_lines(db, order_id) == []
    still = f"SELECT cod_phone_confirmed_at = '{second_call}' FROM public.orders"
    assert _sql_ok(db, f"{still} WHERE id = '{order_id}'")[0] == "t"


def _wait_until_both_blocked(db: PgConn, undos: list[Any]) -> None:  # noqa: F811
    for _ in range(400):
        waiting = _sql_ok(
            db,
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND state = 'active' AND datname = current_database()",
        )[0]
        if int(waiting) >= 2:
            return
        time.sleep(0.05)
    raise AssertionError(f"both undos should wait for the order: {undos}")


def test_two_undos_at_once_clear_one_confirmation_once(db: PgConn) -> None:  # noqa: F811
    order_id, _ = _ready_order_and_courier(db)
    _confirm_at(db, order_id, FIRST_CALL)
    with psycopg.connect(db.dsn) as holder:
        holder.execute("SELECT id FROM public.orders WHERE id = %s FOR UPDATE", (order_id,))
        undos = [_in_thread(lambda: _undo(db, order_id)) for _ in range(2)]
        _wait_until_both_blocked(db, undos)
        holder.commit()
    for thread, _box in undos:
        thread.join(timeout=20)
        assert not thread.is_alive()
    assert all("error" not in box for _thread, box in undos), undos
    results = [box.get("result") for _thread, box in undos]
    cleared = [result for result in results if result is not None]
    assert len(cleared) == 1, results
    assert cleared[0]["cod_phone_confirmed_by"] == ADMIN_ID
    assert not _confirmed(db, order_id)
    assert len(_undo_lines(db, order_id)) == 1


def test_the_audit_line_is_saved_with_the_undo(db: PgConn) -> None:  # noqa: F811
    order_id, _ = _ready_order_and_courier(db)
    _confirm_at(db, order_id, FIRST_CALL)
    before = _undo(db, order_id)
    (line,) = _undo_lines(db, order_id)
    assert str(line["actor"]) == ADMIN_ID
    assert line["before"] == before
    assert line["after"] == {"cod_phone_confirmed_at": None, "undone": True}
    assert line["actor_roles"] == ["admin", "superadmin"]
    assert line["request_id"] == "req-o'1"
    assert line["outcome"] == "success"


def test_nothing_is_undone_when_the_audit_line_cannot_be_saved(db: PgConn) -> None:  # noqa: F811
    order_id, _ = _ready_order_and_courier(db)
    _confirm_at(db, order_id, FIRST_CALL)
    with psycopg.connect(db.dsn, autocommit=True) as conn:
        conn.execute(
            "ALTER TABLE public.audit_log ADD CONSTRAINT test_no_undo_lines "
            "CHECK (action <> 'admin.cod.undo_confirm_phone') NOT VALID"
        )
        try:
            with pytest.raises(RuntimeError, match="test_no_undo_lines"):
                _undo(db, order_id)
        finally:
            conn.execute("ALTER TABLE public.audit_log DROP CONSTRAINT test_no_undo_lines")
    assert _confirmed(db, order_id)
    assert _undo_lines(db, order_id) == []


def test_undo_returns_what_it_cleared_and_a_repeat_changes_nothing(
    db: PgConn,  # noqa: F811
) -> None:
    order_id, _ = _ready_order_and_courier(db)
    _sql_ok(
        db,
        "UPDATE public.orders SET cod_phone_confirmed_at = '2026-12-01 10:00:00+00', "
        f"cod_phone_confirmed_by = '{ADMIN_ID}' WHERE id = '{order_id}' RETURNING id",
    )
    before = _undo(db, order_id)
    assert before["cod_phone_confirmed_by"] == ADMIN_ID
    assert before["cod_phone_confirmed_at"].startswith("2026-12-01T10:00:00")
    assert not _confirmed(db, order_id)
    assert _undo(db, order_id) is None


@pytest.mark.parametrize("job", ["requested", "accepted", "picked_up"])
def test_an_undo_is_refused_while_a_courier_job_is_open(db: PgConn, job: str) -> None:  # noqa: F811
    order_id, courier_id = _ready_order_and_courier(db)
    _sql_ok(
        db,
        "INSERT INTO public.dispatch_requests (order_id, courier_partner_id, status, created_by) "
        f"VALUES ('{order_id}', '{courier_id}', '{job}', '{ADMIN_ID}') RETURNING id",
    )
    with pytest.raises(AppError) as refused:
        _undo(db, order_id)
    assert refused.value.code == "cod_phone_undo_courier_booked"
    assert _confirmed(db, order_id)
    assert _undo_lines(db, order_id) == []


@pytest.mark.parametrize("status", ["placed", "confirmed", "processing", "ready"])
def test_an_order_not_sent_yet_can_be_undone(db: PgConn, status: str) -> None:  # noqa: F811
    order_id = _make_order(db, status=status, cod=True)
    assert _undo(db, order_id) is not None
    assert not _confirmed(db, order_id)
