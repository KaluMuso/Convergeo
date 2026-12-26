"""Event ticket sales board: counts must not truncate at PostgREST max_rows (1,000)."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from app.routers.admin_boards_event_tickets import (
    _fetch_ticket_types_for_board,
    _sold_counts_by_ticket_type,
    event_ticket_sales_board,
)
from app.services.db import reset_pools
from app.services.db_chunk import POSTGREST_PAGE_SIZE
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)

CUSTOMER = "11111111-1111-1111-1111-111111111111"
SHOP_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
EVENT_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
INSTANCE_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"
TYPE_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa3"
POSTGREST_MAX_ROWS = 1000
OVER_CAP_TICKETS = POSTGREST_MAX_ROWS + 1


def _cleanup(db: PgConn) -> None:
    result = db.run_script(
        "BEGIN;\n"
        'SET LOCAL "request.jwt.claims" = \'{"role":"service_role"}\';\n'
        f"DELETE FROM public.tickets WHERE ticket_type_id = '{TYPE_ID}';\n"
        f"DELETE FROM public.ticket_types WHERE id = '{TYPE_ID}';\n"
        f"DELETE FROM public.event_instances WHERE id = '{INSTANCE_ID}';\n"
        f"DELETE FROM public.events WHERE id = '{EVENT_ID}';\n"
        "COMMIT;\n"
    )
    assert result.ok, result.error


@pytest.fixture
def live(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> Generator[PgConn, None, None]:
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)
    _cleanup(db)
    yield db
    _cleanup(db)
    reset_pools()


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    if not shutil.which("psql"):
        pytest.skip("psql not installed")
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        conn.run("DROP SCHEMA IF EXISTS public CASCADE")
        conn.run("CREATE SCHEMA public")
        conn.run("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


def _seed_event_catalog(db: PgConn) -> None:
    slug = f"evt-board-{EVENT_ID[:8]}"
    script = f"""
BEGIN;
SET LOCAL "request.jwt.claims" = '{{"role":"service_role"}}';
INSERT INTO public.events (
  id, organiser_vendor_id, title, slug, venue, lat, lng, status, visibility
) VALUES (
  '{EVENT_ID}', '{SHOP_B}', 'Board Cap Event', '{slug}',
  'Lusaka Showgrounds', -15.4167, 28.2833, 'published', 'public'
);
INSERT INTO public.event_instances (id, event_id, starts_at, capacity)
VALUES ('{INSTANCE_ID}', '{EVENT_ID}', '2026-12-01T18:00:00Z', 5000);
INSERT INTO public.ticket_types (
  id, event_id, kind, name, price_ngwee, qty_cap, attendee_named
) VALUES (
  '{TYPE_ID}', '{EVENT_ID}', 'fixed', 'GA', 50000, NULL, false
);
COMMIT;
"""
    result = db.run_script(script)
    assert result.ok, result.error


def _seed_tickets(db: PgConn, *, count: int) -> None:
    script = f"""
BEGIN;
INSERT INTO public.tickets (id, instance_id, ticket_type_id, holder_user_id, status)
SELECT
  gen_random_uuid(),
  '{INSTANCE_ID}',
  '{TYPE_ID}',
  '{CUSTOMER}',
  'issued'
FROM generate_series(1, {count});
COMMIT;
"""
    result = db.run_script(script)
    assert result.ok, result.error


class _TypesQuery:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._offset = 0
        self._limit = POSTGREST_PAGE_SIZE

    def select(self, _columns: str) -> _TypesQuery:
        return self

    def in_(self, _column: str, _values: list[str]) -> _TypesQuery:
        return self

    def order(self, _column: str) -> _TypesQuery:
        return self

    def range(self, start: int, end: int) -> _TypesQuery:
        self._offset = start
        self._limit = end - start + 1
        return self

    def execute(self) -> Any:
        page = self._rows[self._offset : self._offset + self._limit]
        return type("Response", (), {"data": page})()


class _TicketsQuery:
    """Simulates Supabase PostgREST silently capping selects at max_rows."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def select(self, _columns: str) -> _TicketsQuery:
        return self

    def in_(self, _column: str, _values: list[str]) -> _TicketsQuery:
        return self

    def neq(self, _column: str, _value: str) -> _TicketsQuery:
        return self

    def execute(self) -> Any:
        capped = self._rows[:POSTGREST_MAX_ROWS]
        return type("Response", (), {"data": capped})()


class _BoardClient:
    def __init__(
        self, *, type_rows: list[dict[str, Any]], ticket_rows: list[dict[str, Any]]
    ) -> None:
        self._type_rows = type_rows
        self._ticket_rows = ticket_rows

    def table(self, name: str) -> Any:
        if name == "ticket_types":
            return _TypesQuery(self._type_rows)
        if name == "tickets":
            return _TicketsQuery(self._ticket_rows)
        raise AssertionError(f"unexpected table {name}")


class _ServiceWrapper:
    def __init__(self, client: _BoardClient) -> None:
        self.client = client


def test_sold_counts_exceed_postgrest_max_rows(live: PgConn) -> None:
    _seed_event_catalog(live)
    _seed_tickets(live, count=OVER_CAP_TICKETS)

    sold = _sold_counts_by_ticket_type()
    assert sold[str(TYPE_ID)] == OVER_CAP_TICKETS


def test_board_reports_sales_above_postgrest_cap(live: PgConn) -> None:
    """Would report 1,000 (truncated) if tickets were counted via PostgREST row select."""
    _seed_event_catalog(live)
    _seed_tickets(live, count=OVER_CAP_TICKETS)

    type_row = {
        "id": TYPE_ID,
        "event_id": EVENT_ID,
        "name": "GA",
        "price_ngwee": 50_000,
        "kind": "fixed",
        "events": {"id": EVENT_ID, "title": "Board Cap Event", "status": "published"},
    }
    ticket_rows = [{"ticket_type_id": TYPE_ID, "status": "issued"} for _ in range(OVER_CAP_TICKETS)]
    service = _ServiceWrapper(_BoardClient(type_rows=[type_row], ticket_rows=ticket_rows))

    board = event_ticket_sales_board(service)
    assert len(board.events) == 1
    assert board.events[0].tickets_sold == OVER_CAP_TICKETS
    assert board.events[0].tiers[0].sold == OVER_CAP_TICKETS


def test_fetch_ticket_types_paginates_past_first_page() -> None:
    type_rows = [
        {
            "id": str(uuid.uuid4()),
            "event_id": str(uuid.uuid4()),
            "name": f"Tier {index}",
            "price_ngwee": 1000,
            "kind": "fixed",
            "events": {
                "id": str(uuid.uuid4()),
                "title": f"Event {index}",
                "status": "published",
            },
        }
        for index in range(POSTGREST_PAGE_SIZE + 5)
    ]
    client = _BoardClient(type_rows=type_rows, ticket_rows=[])

    fetched = _fetch_ticket_types_for_board(client)
    assert len(fetched) == POSTGREST_PAGE_SIZE + 5
