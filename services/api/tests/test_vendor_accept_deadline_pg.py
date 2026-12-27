"""Which paid orders the vendor acceptance deadline may cancel, on a real database.

Only goods wait for a shop to accept them. Tickets and service bookings stay ``placed``
after payment, so the job must never list (and so never cancel and refund) one of those.
Skipped when no Postgres is reachable.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from app.routers.internal_order_jobs import _list_unaccepted_paid_candidates
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
    seed_matrix_fixtures,
)
from tests.test_release import GROSS_NGEWEE, _insert_order

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
SINCE = NOW - timedelta(days=30)


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    seed_matrix_fixtures(conn)
    yield conn


@pytest.fixture(autouse=True)
def _db_url_env(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_DB_URL", db.dsn)


def _paid_order(db: PgConn, *, kinds: tuple[str, ...], paid_hours_ago: int = 30) -> str:
    """A paid order still ``placed``, with one line of each kind."""
    order_id, group_id = str(uuid.uuid4()), str(uuid.uuid4())
    paid_at = (NOW - timedelta(hours=paid_hours_ago)).isoformat()
    _insert_order(db, order_id=order_id, group_id=group_id, status="placed")
    lines = "".join(
        "INSERT INTO public.order_items "
        "(id, order_id, item_kind, qty, unit_price_ngwee, title_snapshot) VALUES "
        f"('{uuid.uuid4()}', '{order_id}', '{kind}', 1, 1000, 'Line');"
        for kind in kinds
    )
    result = db.run(
        f"DELETE FROM public.order_items WHERE order_id = '{order_id}';{lines}"
        "INSERT INTO public.payments (id, checkout_group_id, provider, rail, amount_ngwee, "
        "status, lenco_reference, created_at, updated_at) VALUES "
        f"('{uuid.uuid4()}', '{group_id}', 'lenco', 'mtn', {GROSS_NGEWEE}, 'success', "
        f"'pay-{order_id}', '{paid_at}', '{paid_at}');"
    )
    assert result.ok, result.error
    collected = db.run(f"SELECT public.order_has_collected_money('{order_id}');")
    assert collected.ok and collected.rows == ["t"]
    return order_id


def _candidates() -> set[str]:
    return set(
        _list_unaccepted_paid_candidates(limit=200, cursor=None, now=NOW, hours=24, since=SINCE)
    )


def test_a_goods_order_past_the_deadline_is_listed(db: PgConn) -> None:
    assert _paid_order(db, kinds=("product", "product")) in _candidates()


def test_a_goods_order_inside_the_deadline_is_not_listed(db: PgConn) -> None:
    assert _paid_order(db, kinds=("product",), paid_hours_ago=2) not in _candidates()


@pytest.mark.parametrize(
    "kinds",
    [
        ("ticket",),
        ("service_deposit",),
        ("service_balance",),
        ("product", "ticket"),
        ("product", "service_deposit"),
        (),
    ],
)
def test_tickets_and_services_are_never_listed(db: PgConn, kinds: tuple[str, ...]) -> None:
    assert _paid_order(db, kinds=kinds) not in _candidates()
