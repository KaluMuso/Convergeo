"""Every path that marks an order delivered queues the buyer email once (real Postgres)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from app.routers import admin_orders
from app.services.dispatch import service as dispatch_service
from app.services.dispatch.state import DispatchStatus
from app.services.notifications import lifecycle
from app.services.orders import delivered_email
from app.services.orders.state import (
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    transition_order,
)
from app.services.pickup.issue import issue_pickup_tokens
from app.services.pickup.tokens import derive_pin
from app.services.pickup.verify import verify_pickup_by_pin
from postgrest.exceptions import APIError
from tests import test_courier_dispatch as _dispatch_tests
from tests.rls.conftest import PgConn
from tests.test_courier_dispatch import (
    ADMIN_ID,
    COD_TOTAL_NGWEE,
    CUSTOMER_ID,
    SHOP_A,
    VENDOR_A_OWNER,
    _advance_to_picked_up,
    _create,
    _handover_code,
    _make_order,
    _order_status,
    _sql_ok,
)

db = _dispatch_tests.db
db_url_env = _dispatch_tests.db_url_env
flag_on = _dispatch_tests.flag_on

pytestmark = pytest.mark.usefixtures("flag_on")


def _lit(value: Any) -> str:
    text = json.dumps(value) if isinstance(value, dict) else str(value)
    return "'" + text.replace("'", "''") + "'"


class _SqlQuery:
    """The few PostgREST calls the email uses, run as SQL on the test database."""

    def __init__(self, db: PgConn, table: str) -> None:
        self._db, self._table = db, table
        self._where: list[str] = []
        self._insert: dict[str, Any] | None = None

    def select(self, *_columns: str) -> _SqlQuery:
        return self

    def eq(self, column: str, value: str) -> _SqlQuery:
        self._where.append(f"{column} = {_lit(value)}")
        return self

    def limit(self, _count: int) -> _SqlQuery:
        return self

    def insert(self, row: dict[str, Any]) -> _SqlQuery:
        self._insert = row
        return self

    def execute(self) -> SimpleNamespace:
        if self._insert is not None:
            columns = ", ".join(self._insert)
            values = ", ".join(_lit(v) for v in self._insert.values())
            result = self._db.run(f"INSERT INTO public.{self._table} ({columns}) VALUES ({values})")
            if not result.ok:
                raise APIError({"code": result.sqlstate, "message": result.error})
            return SimpleNamespace(data=[self._insert])
        rows = _sql_ok(
            self._db,
            f"SELECT row_to_json(t)::text FROM public.{self._table} t "
            f"WHERE {' AND '.join(self._where)}",
        )
        return SimpleNamespace(data=[json.loads(row) for row in rows])


@pytest.fixture
def switch_on(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true")
    client = SimpleNamespace(table=lambda name: _SqlQuery(db, name))
    monkeypatch.setattr(lifecycle, "_service_client", lambda _client: client)


def _emails(db: PgConn, order_id: str) -> list[dict[str, Any]]:
    rows = _sql_ok(
        db,
        "SELECT row_to_json(t)::text FROM public.notification_outbox t "
        f"WHERE dedupe_key LIKE 'order_delivered:{order_id}:%'",
    )
    return [json.loads(row) for row in rows]


def _bells(db: PgConn, order_id: str) -> list[str]:
    return _sql_ok(
        db,
        "SELECT audience FROM public.in_app_notifications "
        f"WHERE dedupe_key = 'order_delivered:{order_id}' ORDER BY audience",
    )


def _by_admin_courier_board(db: PgConn) -> str:
    order_id, _courier, dispatch_id = _create(db)
    _advance_to_picked_up(dispatch_id)
    dispatch_service.transition_dispatch_admin(
        dispatch_id=dispatch_id,
        to_status=DispatchStatus.DELIVERED,
        actor_id=ADMIN_ID,
        pod_photo_public_id="pod/1",
        cod_collected_ngwee=COD_TOTAL_NGWEE,
        cod_collected_method="cash",
    )
    return order_id


def _by_handover_code(db: PgConn) -> str:
    order_id, _courier, dispatch_id = _create(db)
    _advance_to_picked_up(dispatch_id)
    dispatch_service.verify_handover_code(
        dispatch_id=dispatch_id, code=_handover_code(db, dispatch_id), actor_id=ADMIN_ID
    )
    return order_id


def _by_admin_manual_dispatch(db: PgConn) -> str:
    order_id = _make_order(db, status="shipped")
    row = {"status": "shipped", "cod": True, "cod_phone_confirmed_at": "2026-12-25T10:00:00Z"}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(admin_orders, "_load_order_row", lambda *_a: row)
        asyncio.run(
            admin_orders.manual_dispatch(
                UUID(order_id),
                admin_orders.DispatchRequest(
                    courier="other",
                    courier_other="Staff",
                    tracking_note="Handed over",
                    event=OrderEvent.MARK_DELIVERED,
                ),
                MagicMock(id=ADMIN_ID),
                MagicMock(),
                MagicMock(),
            )
        )
    return order_id


def _by_admin_intervention(db: PgConn) -> str:
    order_id = _make_order(db, status="shipped")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(admin_orders, "_load_order_row", lambda *_a: {"status": "shipped"})
        asyncio.run(
            admin_orders.intervene_order(
                UUID(order_id),
                admin_orders.InterventionRequest(event=OrderEvent.MARK_DELIVERED, reason="Fix"),
                MagicMock(id=ADMIN_ID),
                MagicMock(),
                MagicMock(),
            )
        )
    return order_id


def _by_pickup_pin(db: PgConn) -> str:
    order_id = _make_order(db, status="ready", fulfilment="pickup")
    version = issue_pickup_tokens(order_id=order_id).token_version
    verify_pickup_by_pin(
        order_id=order_id,
        pin=derive_pin(order_id=order_id, version=version),
        vendor_id=SHOP_A,
        actor_id=VENDOR_A_OWNER,
    )
    return order_id


def _by_role(role: ActorRole, actor_id: str) -> Callable[[PgConn], str]:
    def deliver(db: PgConn) -> str:
        order_id = _make_order(db, status="shipped")
        transition_order(
            order_id=order_id,
            event=OrderEvent.MARK_DELIVERED,
            actor_role=role,
            actor_id=actor_id,
            note="Delivered",
        )
        return order_id

    return deliver


PATHS: dict[str, Callable[[PgConn], str]] = {
    "admin_courier_board": _by_admin_courier_board,
    "handover_code": _by_handover_code,
    "admin_manual_dispatch": _by_admin_manual_dispatch,
    "admin_intervention": _by_admin_intervention,
    "pickup_pin": _by_pickup_pin,
    "vendor": _by_role(ActorRole.VENDOR, VENDOR_A_OWNER),
    "system": _by_role(ActorRole.SYSTEM, SYSTEM_ACTOR_ID),
}


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("path", PATHS)
def test_every_delivery_path_queues_one_email_and_no_bell(db: PgConn, path: str) -> None:
    order_id = PATHS[path](db)
    assert _order_status(db, order_id) == "delivered"
    lifecycle.notify_order_transition(order_id, "delivered")  # retry: no second row
    [row] = _emails(db, order_id)
    assert row["channel"] == "email"
    assert row["template"] == delivered_email.DELIVERED_REPORT_TEMPLATE
    assert row["payload"]["recipient_id"] == CUSTOMER_ID
    [event_at] = _sql_ok(
        db,
        "SELECT to_json(created_at)#>>'{}' FROM public.order_events "
        f"WHERE order_id = '{order_id}' AND to_status = 'delivered'",
    )
    deadline = datetime.fromisoformat(row["payload"]["report_deadline"])
    assert deadline - datetime.fromisoformat(event_at) == timedelta(hours=48)
    assert _bells(db, order_id) == []


@pytest.mark.usefixtures("switch_on")
def test_deadline_follows_the_release_setting(db: PgConn) -> None:
    set_hours = (
        "UPDATE public.platform_config SET value = '{}'::jsonb "
        "WHERE key = 'release_after_delivered_hours'"
    )
    _sql_ok(db, set_hours.format(24))
    try:
        assert delivered_email.report_window_hours() == 24
    finally:
        _sql_ok(db, set_hours.format(48))


@pytest.mark.usefixtures("switch_on")
def test_whatsapp_row_still_writes_its_bells_once(db: PgConn) -> None:
    order_id = _by_admin_manual_dispatch(db)
    _sql_ok(
        db,
        "INSERT INTO public.notification_outbox (dedupe_key, channel, template, payload) VALUES "
        f"('order_delivered:{order_id}:whatsapp', 'whatsapp', 'order_delivered', "
        f"'{json.dumps({'order_id': order_id, 'recipient_id': CUSTOMER_ID})}')",
    )
    assert _bells(db, order_id) == ["customer", "vendor"]


def test_switch_off_queues_nothing(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, raising=False)
    order_id = _by_admin_manual_dispatch(db)
    assert _order_status(db, order_id) == "delivered"
    assert _emails(db, order_id) == []
