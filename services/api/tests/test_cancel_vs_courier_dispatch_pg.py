"""An admin 'goods returned' cancellation and a courier dispatch must not race (real Postgres).

Codex review of #2105: the courier-job check ran outside the locked cancellation, so a dispatch
created in between could leave an open courier job on a cancelled order, or a cancel could
restock goods a courier still held. Both paths now take the same order row lock and recheck
under it. These tests hold that lock by hand to force each order of events, then race the real
calls repeatedly.

Needs a fully migrated, disposable Postgres (SUPABASE_DB_URL). Skips without one; set
CANCEL_DISPATCH_PG_REQUIRED=1 to fail instead.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Generator
from typing import Any

import psycopg
import pytest
from app.errors import AppError
from app.services.dispatch import service as dispatch_service
from app.services.orders.state import ActorRole, OrderEvent, transition_order
from tests.rls.conftest import PgConn
from tests.test_courier_dispatch import (  # noqa: F401  (fixtures)
    ADMIN_ID,
    _make_courier,
    _make_order,
    _set_flag,
    _sql_ok,
    db,
    db_url_env,
)

REQUIRED = os.environ.get("CANCEL_DISPATCH_PG_REQUIRED") == "1"
CONSUMED = 2
LISTING_ID = "c0ffee00-0000-4000-8000-00000000d15a"
START_STOCK = 3


@pytest.fixture(autouse=True)
def _dispatch_flag(db: PgConn, db_url_env: None) -> Generator[None, None, None]:  # noqa: F811
    _set_flag(db, True)
    yield
    _set_flag(db, False)


def _shipped_order_with_stock(db: PgConn) -> tuple[str, str]:  # noqa: F811
    """A shipped delivery order, its first courier attempt failed, whose two units came out of
    a tracked listing's stock. This is the only shipped state where a courier can be sent again."""
    order_id = _make_order(db, status="shipped", cod=True)
    first_courier = _make_courier(db)
    _sql_ok(
        db,
        "INSERT INTO public.dispatch_requests (order_id, courier_partner_id, status, "
        "cod_amount_ngwee, direction, attempt_no, picked_up_at, failed_at, failure_code, "
        "created_by) "
        f"VALUES ('{order_id}', '{first_courier}', 'failed', 0, 'delivery', 1, now(), now(), "
        f"'customer_unavailable', '{ADMIN_ID}')",
    )
    # One shared listing (the vendor has a listing cap); every test resets its stock.
    listing_id = _sql_ok(
        db,
        f"""
WITH l AS (
  INSERT INTO public.vendor_listings (
    id, vendor_id, product_id, price_ngwee, condition, stock_mode, stock_qty, status
  ) SELECT '{LISTING_ID}', o.vendor_id, p.id, 1000, 'new', 'tracked', {START_STOCK}, 'active'
    FROM public.orders o, LATERAL (SELECT id FROM public.products LIMIT 1) p
    WHERE o.id = '{order_id}'
      AND NOT EXISTS (SELECT 1 FROM public.vendor_listings WHERE id = '{LISTING_ID}')
  RETURNING id
), u AS (
  UPDATE public.vendor_listings SET stock_qty = {START_STOCK}
  WHERE id = '{LISTING_ID}' AND NOT EXISTS (SELECT 1 FROM l)
  RETURNING id
), ids AS (
  SELECT id FROM l UNION ALL SELECT id FROM u
), c AS (
  INSERT INTO public.order_item_stock_consumption (
    order_item_id, order_id, listing_id, listing_qty
  )
  SELECT (SELECT id FROM public.order_items WHERE order_id = '{order_id}' LIMIT 1),
         '{order_id}', ids.id, {CONSUMED} FROM ids
  RETURNING 1
)
SELECT id FROM ids;
""",
    )[0]
    return order_id, listing_id


def _stock(db: PgConn, listing_id: str) -> int:  # noqa: F811
    return int(
        _sql_ok(db, f"SELECT stock_qty FROM public.vendor_listings WHERE id='{listing_id}'")[0]
    )


def _status(db: PgConn, order_id: str) -> str:  # noqa: F811
    return _sql_ok(db, f"SELECT status FROM public.orders WHERE id='{order_id}'")[0]


def _open_jobs(db: PgConn, order_id: str) -> int:  # noqa: F811
    return int(
        _sql_ok(
            db,
            "SELECT count(*) FROM public.dispatch_requests WHERE order_id = "
            f"'{order_id}' AND status IN ('requested','accepted','picked_up')",
        )[0]
    )


def _admin_goods_returned_cancel(order_id: str) -> Any:
    return transition_order(
        order_id=order_id,
        event=OrderEvent.CANCEL,
        actor_role=ActorRole.ADMIN,
        actor_id=ADMIN_ID,
        note="goods came back",
        refund_path=True,
        return_restock=True,
        require_no_courier_job=True,
    )


def _create_dispatch(order_id: str, courier_id: str) -> Any:
    return dispatch_service.create_dispatch(
        order_id=order_id, courier_partner_id=courier_id, actor_id=ADMIN_ID
    )


def _in_thread(fn: Callable[[], Any]) -> tuple[threading.Thread, dict[str, Any]]:
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["result"] = fn()
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, box


def _wait_until_blocked(db: PgConn, order_id: str, box: dict[str, Any]) -> None:  # noqa: F811
    """Wait until another session is queued behind the order row lock."""
    for _ in range(400):
        waiting = _sql_ok(
            db,
            "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
            "AND state = 'active' AND pid <> pg_backend_pid() "
            # Other test files run at the same time in their own databases on this server.
            "AND datname = current_database()",
        )[0]
        if int(waiting) >= 1:
            return
        time.sleep(0.05)
    raise AssertionError(f"nothing queued behind the lock on order {order_id}: {box}")


def test_dispatch_waits_for_a_cancellation_and_is_then_refused(
    db: PgConn,  # noqa: F811
) -> None:
    order_id, listing_id = _shipped_order_with_stock(db)
    courier_id = _make_courier(db, zones=(("lusaka_a", 1500),))
    holder = psycopg.connect(db.dsn, autocommit=False)
    try:
        holder.execute("SELECT id FROM public.orders WHERE id = %s FOR UPDATE", (order_id,))
        thread, box = _in_thread(lambda: _create_dispatch(order_id, courier_id))
        _wait_until_blocked(db, order_id, box)
        # The cancellation commits while the dispatch is queued behind it.
        holder.execute("SET LOCAL app.order_return_restock = 'on'")
        holder.execute("UPDATE public.orders SET status = 'cancelled' WHERE id = %s", (order_id,))
        holder.commit()
    finally:
        holder.close()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.code == "dispatch_order_cancelled", box
    assert _open_jobs(db, order_id) == 0
    assert _status(db, order_id) == "cancelled"
    assert _stock(db, listing_id) == START_STOCK + CONSUMED


def test_cancellation_waits_for_a_dispatch_and_is_then_refused(
    db: PgConn,  # noqa: F811
) -> None:
    order_id, listing_id = _shipped_order_with_stock(db)
    courier_id = _make_courier(db, zones=(("lusaka_a", 1500),))
    holder = psycopg.connect(db.dsn, autocommit=False)
    try:
        holder.execute("SELECT id FROM public.orders WHERE id = %s FOR UPDATE", (order_id,))
        thread, box = _in_thread(lambda: _admin_goods_returned_cancel(order_id))
        _wait_until_blocked(db, order_id, box)
        # A courier job commits while the cancellation is queued behind it.
        holder.execute(
            "INSERT INTO public.dispatch_requests "
            "(order_id, courier_partner_id, status, created_by) VALUES (%s, %s, 'requested', %s)",
            (order_id, courier_id, ADMIN_ID),
        )
        holder.commit()
    finally:
        holder.close()
    thread.join(timeout=20)
    assert not thread.is_alive()
    error = box.get("error")
    assert isinstance(error, AppError) and error.http_status == 409, box
    assert "courier job" in error.message
    assert _status(db, order_id) == "shipped"
    assert _stock(db, listing_id) == START_STOCK  # nothing restocked
    assert _open_jobs(db, order_id) == 1


def test_cancel_without_a_courier_job_restocks_exactly_once(db: PgConn) -> None:  # noqa: F811
    order_id, listing_id = _shipped_order_with_stock(db)
    _admin_goods_returned_cancel(order_id)
    assert _status(db, order_id) == "cancelled"
    assert _stock(db, listing_id) == START_STOCK + CONSUMED
    with pytest.raises(AppError):
        _admin_goods_returned_cancel(order_id)  # a second call changes nothing
    assert _stock(db, listing_id) == START_STOCK + CONSUMED


@pytest.mark.parametrize("round_no", range(6))
def test_racing_calls_never_leave_a_job_on_a_cancelled_order(
    db: PgConn,  # noqa: F811
    round_no: int,
) -> None:
    order_id, listing_id = _shipped_order_with_stock(db)
    courier_id = _make_courier(db, zones=(("lusaka_a", 1500),))
    go = threading.Barrier(2)

    def synced(fn: Callable[[], Any]) -> Callable[[], Any]:
        def call() -> Any:
            go.wait(timeout=10)
            return fn()

        return call

    t_cancel, cancel = _in_thread(synced(lambda: _admin_goods_returned_cancel(order_id)))
    t_dispatch, dispatch = _in_thread(synced(lambda: _create_dispatch(order_id, courier_id)))
    t_cancel.join(timeout=30)
    t_dispatch.join(timeout=30)
    assert not t_cancel.is_alive() and not t_dispatch.is_alive()

    cancelled = _status(db, order_id) == "cancelled"
    jobs = _open_jobs(db, order_id)
    stock = _stock(db, listing_id)
    assert not (cancelled and jobs), (cancel, dispatch)
    if cancelled:
        assert "error" not in cancel and "error" in dispatch
        assert stock == START_STOCK + CONSUMED
    else:
        assert "error" in cancel and jobs == 1 and "error" not in dispatch
        assert stock == START_STOCK
