"""Every path that marks an order delivered queues the buyer email once (real Postgres)."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import httpx
import pytest
from app.routers import admin_orders
from app.services.dispatch import service as dispatch_service
from app.services.dispatch.state import DispatchStatus
from app.services.notifications import lifecycle
from app.services.notifications.adapters.base import FailureKind, OutboxMessage, SendResult
from app.services.notifications.adapters.email import ResendEmailAdapter
from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.notifications.dispatcher import NotificationDispatcher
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
    if value is None:
        return "NULL"
    text = json.dumps(value) if isinstance(value, dict) else str(value)
    return "'" + text.replace("'", "''") + "'"


class _SqlQuery:
    """The few PostgREST calls the email and the dispatcher use, run as SQL."""

    def __init__(self, db: PgConn, table: str) -> None:
        self._db, self._table = db, table
        self._where: list[str] = []
        self._insert: dict[str, Any] | None = None
        self._update: dict[str, Any] | None = None
        self._tail = ""
        self._single = False

    def select(self, *_columns: str) -> _SqlQuery:
        return self

    def eq(self, column: str, value: str) -> _SqlQuery:
        self._where.append(f"{column} = {_lit(value)}")
        return self

    def in_(self, column: str, values: list[str]) -> _SqlQuery:
        self._where.append(f"{column} IN ({', '.join(_lit(v) for v in values)})")
        return self

    def or_(self, filters: str) -> _SqlQuery:
        due = filters.partition("next_retry_at.lte.")[2]
        assert due, filters
        self._where.append(f"(next_retry_at IS NULL OR next_retry_at <= {_lit(due)})")
        return self

    def order(self, column: str) -> _SqlQuery:
        self._tail += f" ORDER BY {column}"
        return self

    def limit(self, count: int) -> _SqlQuery:
        self._tail += f" LIMIT {count}"
        return self

    def maybe_single(self) -> _SqlQuery:
        self._single = True
        return self

    def insert(self, row: dict[str, Any]) -> _SqlQuery:
        self._insert = row
        return self

    def update(self, body: dict[str, Any]) -> _SqlQuery:
        self._update = body
        return self

    def execute(self) -> SimpleNamespace:
        if self._insert is not None:
            columns = ", ".join(self._insert)
            values = ", ".join(_lit(v) for v in self._insert.values())
            result = self._db.run(f"INSERT INTO public.{self._table} ({columns}) VALUES ({values})")
            if not result.ok:
                raise APIError({"code": result.sqlstate, "message": result.error})
            return SimpleNamespace(data=[self._insert])
        where = " AND ".join(self._where) or "true"
        if self._update is not None:
            sets = ", ".join(f"{k} = {_lit(v)}" for k, v in self._update.items())
            query = (
                f"WITH t AS (UPDATE public.{self._table} SET {sets} WHERE {where} RETURNING *) "
                "SELECT row_to_json(t)::text FROM t"
            )
        else:
            query = (
                f"SELECT row_to_json(t)::text FROM public.{self._table} t WHERE {where}{self._tail}"
            )
        data = [json.loads(row) for row in _sql_ok(self._db, query)]
        if self._single:
            return SimpleNamespace(data=data[0] if data else None)
        return SimpleNamespace(data=data)


def _client(db: PgConn) -> SimpleNamespace:
    return SimpleNamespace(table=lambda name: _SqlQuery(db, name))


@pytest.fixture
def switch_on(db: PgConn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true")
    client = _client(db)
    monkeypatch.setattr(lifecycle, "_service_client", lambda _client: client)


def _emails(db: PgConn, order_id: str) -> list[dict[str, Any]]:
    rows = _sql_ok(
        db,
        "SELECT row_to_json(t)::text FROM public.notification_outbox t "
        f"WHERE dedupe_key LIKE 'order_delivered_report:{order_id}:%'",
    )
    return [json.loads(row) for row in rows]


def _bells(db: PgConn, order_id: str) -> list[str]:
    return _sql_ok(
        db,
        "SELECT audience FROM public.in_app_notifications "
        f"WHERE dedupe_key = 'order_delivered:{order_id}' ORDER BY audience",
    )


def _whatsapp_delivered_rows(db: PgConn, order_id: str) -> list[dict[str, Any]]:
    rows = _sql_ok(
        db,
        "SELECT row_to_json(t)::text FROM public.notification_outbox t "
        f"WHERE template = 'order_delivered' AND payload->>'order_id' = '{order_id}'",
    )
    return [json.loads(row) for row in rows]


def _drop_transition_whatsapp(db: PgConn, order_id: str) -> None:
    """Dispatcher isolation: transition WhatsApp is tested on delivery paths, not parking."""
    _sql_ok(
        db,
        "DELETE FROM public.notification_outbox "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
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
    assert _bells(db, order_id) == ["customer", "vendor"]
    assert len(_whatsapp_delivered_rows(db, order_id)) == 1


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
    _drop_transition_whatsapp(db, order_id)
    _sql_ok(
        db,
        f"DELETE FROM public.in_app_notifications WHERE dedupe_key = 'order_delivered:{order_id}'",
    )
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


# --- the real dispatcher on this database: never a second email by itself -----------------

_SENT = SendResult(success=True)
_RATE_LIMITED = SendResult(success=False, failure_kind=FailureKind.RETRYABLE)
_UNCERTAIN = SendResult(success=False, failure_kind=FailureKind.UNCERTAIN)
_REFUSED = SendResult(success=False, failure_kind=FailureKind.PERMANENT, reason="resend_http_422")


class _Provider:
    """A provider shared by every worker: records each call, and can hold one open."""

    def __init__(self, *results: SendResult) -> None:
        self.results = list(results)
        self.calls: list[str] = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.hold_first = False

    async def send(self, message: OutboxMessage) -> SendResult:
        self.calls.append(str(message.template))
        result = self.results.pop(0) if self.results else _SENT
        if self.hold_first and len(self.calls) == 1:
            self.entered.set()
            assert self.release.wait(timeout=60)
        return result


def _worker(
    db: PgConn,
    email: _Provider,
    *,
    whatsapp: _Provider | None = None,
    fetched: threading.Barrier | None = None,
) -> NotificationDispatcher:
    class Worker(NotificationDispatcher):
        def fetch_pending_rows(self, *, now: datetime | None = None) -> list[dict[str, Any]]:
            rows = super().fetch_pending_rows(now=now)
            if fetched is not None:
                fetched.wait(timeout=60)
            return rows

    return Worker(
        SimpleNamespace(client=_client(db)),
        {"email": email, "whatsapp": whatsapp or _Provider()},
        live_channels=frozenset({"email", "whatsapp"} if whatsapp else {"email"}),
    )


def _run(worker: NotificationDispatcher) -> None:
    asyncio.run(worker.run_batch())


def _delivered(db: PgConn, prefs: dict[str, Any] | None = None) -> str:
    """A delivered order with its email waiting, and nothing else waiting to be sent."""
    _sql_ok(
        db,
        f"UPDATE public.profiles SET notif_prefs = {_lit(prefs or {})} WHERE id = '{CUSTOMER_ID}'",
    )
    order_id = _by_admin_manual_dispatch(db)
    _drop_transition_whatsapp(db, order_id)
    _sql_ok(db, "UPDATE public.notification_outbox SET status = 'sent' WHERE status = 'pending'")
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET status = 'pending' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    return order_id


def _sla_watch_row(db: PgConn, order_id: str) -> None:
    payload = {"order_id": order_id, "recipient_id": CUSTOMER_ID}
    enqueue_outbox_row(
        _client(db),
        event_type="order_delivered",
        entity_id=order_id,
        channel="whatsapp",
        template="order_delivered",
        payload=payload,
    )


def _state(db: PgConn, order_id: str) -> dict[str, tuple[str, dict[str, Any]]]:
    rows = _sql_ok(
        db,
        "SELECT row_to_json(t)::text FROM public.notification_outbox t "
        f"WHERE dedupe_key LIKE '%{order_id}%'",
    )
    return {
        r["dedupe_key"].replace(f":{order_id}", ""): (r["status"], r["payload"])
        for r in map(json.loads, rows)
    }


def _staff_notes(db: PgConn, order_id: str) -> int:
    [count] = _sql_ok(
        db,
        "SELECT count(*) FROM public.audit_log WHERE entity_type = 'order' "
        f"AND entity_id = '{order_id}' AND action = '{delivered_email.DELIVERY_UNKNOWN_ACTION}'",
    )
    return int(count)


def _assert_parked_and_nothing_else(db: PgConn, order_id: str) -> None:
    state = _state(db, order_id)
    status, payload = state["order_delivered_report:email"]
    assert (status, payload.get("delivery_unknown")) == ("failed", True)
    assert state["order_delivered:whatsapp"][1]["suppression_reason"] == (
        "delivered_email_already_queued"
    )
    assert _staff_notes(db, order_id) == 1


@pytest.mark.usefixtures("switch_on")
def test_uncertain_send_is_the_only_email_even_on_repeat_runs(db: PgConn) -> None:
    order_id = _delivered(db)
    email = _Provider(_UNCERTAIN)
    _run(_worker(db, email))
    # The SLA watch queues its own "delivered" row later, and the cron runs again.
    _sla_watch_row(db, order_id)
    _run(_worker(db, email))
    lifecycle.notify_order_transition(order_id, "delivered")
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE]
    _assert_parked_and_nothing_else(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_second_worker_during_an_uncertain_send_sends_nothing(db: PgConn) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(_UNCERTAIN)
    email.hold_first = True
    first = threading.Thread(target=_run, args=(_worker(db, email),))
    first.start()
    try:
        assert email.entered.wait(timeout=60)
        _run(_worker(db, email))  # while the first is still waiting on the provider
    finally:
        email.release.set()
        first.join(timeout=60)
    _sql_ok(db, "UPDATE public.notification_outbox SET next_retry_at = NULL")
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE]
    _assert_parked_and_nothing_else(db, order_id)


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("result", [_SENT, _UNCERTAIN], ids=["accepted", "uncertain"])
def test_two_workers_with_the_same_rows_send_one_email(db: PgConn, result: SendResult) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(result)
    fetched = threading.Barrier(2)
    workers = [
        threading.Thread(target=_run, args=(_worker(db, email, fetched=fetched),)) for _ in "ab"
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=90)
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE]
    assert _staff_notes(db, order_id) == (1 if result is _UNCERTAIN else 0)


@pytest.mark.usefixtures("switch_on")
def test_send_that_was_never_recorded_counts_as_possibly_sent(db: PgConn) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    # A worker died between the provider call and writing the result down.
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET payload = payload || "
        '\'{"_send_started_at": "2026-12-27T00:00:00Z"}\'::jsonb '
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    email = _Provider()
    _run(_worker(db, email))
    _run(_worker(db, email))
    assert email.calls == []
    _assert_parked_and_nothing_else(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_refused_email_still_lets_the_generic_one_go(db: PgConn) -> None:
    order_id = _delivered(db)
    email = _Provider(_REFUSED)
    _run(_worker(db, email))
    _sla_watch_row(db, order_id)
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE, "order_delivered"]
    assert _staff_notes(db, order_id) == 0


@pytest.mark.usefixtures("switch_on")
def test_held_email_leaves_room_for_the_whatsapp_fallback(db: PgConn) -> None:
    """Email switched off and WhatsApp refused: the order update still reaches the buyer."""
    order_id = _delivered(db, {"email": False, "whatsapp": True})
    email, whatsapp = _Provider(), _Provider(_REFUSED)
    _run(_worker(db, email, whatsapp=whatsapp))
    assert email.calls == []
    _sla_watch_row(db, order_id)
    _run(_worker(db, email, whatsapp=whatsapp))
    _run(_worker(db, email, whatsapp=whatsapp))  # the fallback row queued by the run before
    assert (whatsapp.calls, email.calls) == (["order_delivered"], ["order_delivered"])
    assert _state(db, order_id)["order_delivered:email"][0] == "sent"


@pytest.mark.usefixtures("switch_on")
def test_email_off_holds_the_report_email_when_only_email_is_live(db: PgConn) -> None:
    order_id = _delivered(db, {"email": False, "whatsapp": True})
    email = _Provider()
    _run(_worker(db, email))
    assert email.calls == []
    _sla_watch_row(db, order_id)
    _run(_worker(db, email))
    # The order update still goes: it is not an optional email.
    assert email.calls == ["order_delivered"]


@pytest.mark.usefixtures("switch_on")
def test_unreadable_profile_holds_the_report_and_then_parks(db: PgConn) -> None:
    order_id = _delivered(db, {"email": False})
    _sla_watch_row(db, order_id)
    email = _Provider()
    worker = _worker(db, email)
    worker.fetch_recipient = lambda recipient_id: {}  # type: ignore[method-assign]
    _run(worker)
    state = _state(db, order_id)
    assert state["order_delivered_report:email"][0] == "pending"
    assert state["order_delivered:whatsapp"][0] == "pending"
    now = datetime.now(UTC)
    since = now - delivered_email.DELIVERED_EMAIL_MAX_WAIT - timedelta(minutes=1)
    held = {delivered_email.HELD_KEY: {"since": since.isoformat(), "seen": now.isoformat()}}
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = NULL, "
        f"payload = payload || {_lit(held)}::jsonb WHERE status = 'pending'",
    )
    for _ in "ab":
        _retry_now(db)
        _run(worker)
    assert email.calls == []
    assert _state(db, order_id)["order_delivered_report:email"][0] == "failed"
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_a_failed_parking_write_never_lets_the_message_go(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(_REFUSED)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _age_past_the_wait(db, order_id)
    with monkeypatch.context() as broken:
        broken.setattr(NotificationDispatcher, "mark_failed", lambda *args, **kwargs: False)
        _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    _retry_now(db)
    _run(_worker(db, email))  # the report is refused, so it no longer counts
    _retry_now(db)
    _run(_worker(db, email))
    assert "order_delivered" not in email.calls
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_a_wait_that_ran_out_between_looks_is_not_sent_by_whatsapp(db: PgConn) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    now = datetime.now(UTC)
    since = now - delivered_email.DELIVERED_EMAIL_MAX_WAIT - timedelta(minutes=1)
    held = {"since": since.isoformat(), "seen": (now - timedelta(minutes=5)).isoformat()}
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET payload = payload || "
        f"{_lit({delivered_email.HELD_KEY: held})}::jsonb "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
    )
    email, whatsapp = _Provider(), _Provider()
    _run(_worker(db, email, whatsapp=whatsapp))
    assert (email.calls, whatsapp.calls) == ([], [])
    _assert_message_parked(db, order_id)


def test_switched_off_report_does_not_wait_on_an_unreadable_profile(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, switch_on: None
) -> None:
    order_id = _delivered(db)
    monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    worker = _worker(db, _Provider())
    worker.fetch_recipient = lambda recipient_id: {}  # type: ignore[method-assign]
    _run(worker)
    status, payload = _state(db, order_id)["order_delivered_report:email"]
    assert (status, payload["suppression_reason"]) == ("sent", "delivered_email_switched_off")
    assert delivered_email.delivered_email_queued(_client(db), order_id) is False


@pytest.mark.usefixtures("switch_on")
def test_a_wait_near_its_end_is_not_restarted_by_a_gap(db: PgConn) -> None:
    now = datetime.now(UTC)
    since = now - timedelta(minutes=153)
    saved = {"since": since.isoformat(), "seen": (now - timedelta(minutes=35)).isoformat()}
    held = delivered_email.hold_times({delivered_email.HELD_KEY: saved}, now)
    assert delivered_email.waited_too_long(held)


@pytest.mark.usefixtures("switch_on")
def test_the_other_message_of_a_parked_order_is_not_sent(db: PgConn) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET status = 'failed' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    assert delivered_email.record_parked_message(_client(db), order_id, "another-row")
    email = _Provider()
    _run(_worker(db, email))
    assert email.calls == []
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "failed"


@pytest.mark.usefixtures("switch_on")
def test_email_switched_off_just_before_the_send_is_respected(db: PgConn) -> None:
    order_id = _delivered(db)
    email = _Provider()
    worker = _worker(db, email)
    reads = iter([{"notif_prefs": {}}, {"notif_prefs": {"email": False}}])
    worker.fetch_recipient = lambda recipient_id: next(reads)  # type: ignore
    _run(worker)
    assert email.calls == []
    assert (
        _state(db, order_id)["order_delivered_report:email"][1]["suppression_reason"]
        == "channel_opt_out"
    )


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("status", [408, 499, 500, 502, 503, 504, 520, 524, 429])
def test_only_a_plain_refusal_from_resend_is_sent_again(db: PgConn, status: int) -> None:
    """The real Resend adapter: the provider may have accepted before the gateway gave up."""
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET payload = payload || "
        '\'{"email": "buyer@example.test"}\'::jsonb '
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    posts: list[httpx.Request] = []

    def gateway(request: httpx.Request) -> httpx.Response:
        posts.append(request)
        return httpx.Response(status)

    email = ResendEmailAdapter(
        api_key="test",
        client=httpx.AsyncClient(transport=httpx.MockTransport(gateway)),
    )
    worker = NotificationDispatcher(
        SimpleNamespace(client=_client(db)), {"email": email}, live_channels=frozenset({"email"})
    )
    _run(worker)
    _sla_watch_row(db, order_id)
    _sql_ok(db, "UPDATE public.notification_outbox SET next_retry_at = NULL")
    _run(worker)
    if status == 429:  # a plain refusal: tried again, and not reported to staff
        assert len(posts) == 2
        assert _staff_notes(db, order_id) == 0
        return
    assert len(posts) == 1
    _assert_parked_and_nothing_else(db, order_id)


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("first", [_REFUSED, _RATE_LIMITED], ids=["refused", "retried"])
def test_generic_row_waits_until_ours_has_an_outcome(db: PgConn, first: SendResult) -> None:
    """A second worker (or the same batch) reaches the generic row while ours is unfinished."""
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(first, _REFUSED) if first is _RATE_LIMITED else _Provider(first)
    email.hold_first = True
    running = threading.Thread(target=_run, args=(_worker(db, email),))
    running.start()
    try:
        assert email.entered.wait(timeout=60)
        _run(_worker(db, email))
        assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    finally:
        email.release.set()
        running.join(timeout=60)
    for _ in range(2):
        _sql_ok(db, "UPDATE public.notification_outbox SET next_retry_at = NULL")
        _run(_worker(db, email))
    assert email.calls[-1] == "order_delivered"
    assert email.calls.count("order_delivered") == 1


# --- switched off after queuing, and an email that never gets an outcome ------------------


def _retry_now(db: PgConn) -> None:
    _sql_ok(db, "UPDATE public.notification_outbox SET next_retry_at = NULL")


def _age_past_the_wait(db: PgConn, order_id: str, *, seen_ago: timedelta = timedelta(0)) -> None:
    """As if the ordinary message has been held for longer than the maximum wait."""
    now = datetime.now(UTC)
    since = now - delivered_email.DELIVERED_EMAIL_MAX_WAIT - timedelta(minutes=1)
    held = {"since": since.isoformat(), "seen": (now - seen_ago).isoformat()}
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = NULL, "
        f"payload = payload || {_lit({delivered_email.HELD_KEY: held})}::jsonb "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
    )


def _age_rows(db: PgConn, order_id: str) -> None:
    """Both rows were queued long ago: dispatch was down or behind."""
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET created_at = created_at - interval '3 hours' "
        f"WHERE dedupe_key LIKE '%{order_id}%'",
    )


def _assert_message_parked(db: PgConn, order_id: str) -> None:
    status, payload = _state(db, order_id)["order_delivered:whatsapp"]
    assert (status, payload["failure_reason"]) == ("failed", "delivered_email_still_pending")
    [count] = _sql_ok(
        db,
        "SELECT count(*) FROM public.audit_log WHERE entity_type = 'order' "
        f"AND entity_id = '{order_id}' AND action = '{delivered_email.MESSAGE_PARKED_ACTION}'",
    )
    assert int(count) == 1


@pytest.mark.usefixtures("switch_on")
def test_after_five_failed_attempts_the_ordinary_message_goes_once(db: PgConn) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(*[_RATE_LIMITED] * 5)
    for _ in range(4):
        _run(_worker(db, email))
        _retry_now(db)
    assert "order_delivered" not in email.calls
    for _ in range(3):
        _run(_worker(db, email))
        _retry_now(db)
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE] * 5 + ["order_delivered"]


@pytest.mark.usefixtures("switch_on")
def test_email_never_dispatched_parks_the_ordinary_message(db: PgConn) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    email = _Provider()
    _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    for _ in "ab":
        _age_past_the_wait(db, order_id)
        _run(_worker(db, email))
    assert email.calls == []
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_lookup_that_keeps_failing_parks_the_ordinary_message(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    _sql_ok(db, "UPDATE public.notification_outbox SET status = 'sent' WHERE status = 'pending'")
    _sla_watch_row(db, order_id)
    real = _SqlQuery.execute

    def execute(query: _SqlQuery) -> SimpleNamespace:
        if query._update is None and any("order_delivered_report:" in w for w in query._where):
            raise APIError({"code": "57014", "message": "statement timeout"})
        return real(query)

    monkeypatch.setattr(_SqlQuery, "execute", execute)
    email = _Provider()
    _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    _age_past_the_wait(db, order_id)
    _run(_worker(db, email))
    assert email.calls == []
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("retrying", [False, True], ids=["before_first_send", "before_a_retry"])
def test_switched_off_after_queuing_sends_only_the_ordinary_message(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, retrying: bool
) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    email = _Provider(*([_RATE_LIMITED] if retrying else []))
    if retrying:
        _run(_worker(db, email))
        _retry_now(db)
    monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    for _ in "ab":
        _run(_worker(db, email))
        _retry_now(db)
    before = [delivered_email.DELIVERED_REPORT_TEMPLATE] if retrying else []
    assert email.calls == [*before, "order_delivered"]
    status, payload = _state(db, order_id)["order_delivered_report:email"]
    assert (status, payload["suppression_reason"]) == ("sent", "delivered_email_switched_off")


@pytest.mark.parametrize("switched", ["never_on", "on", "off_before_the_retry"])
def test_a_backlog_is_not_parked_on_its_first_look(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, switch_on: None, switched: str
) -> None:
    order_id = _delivered(db)
    _sla_watch_row(db, order_id)
    _age_rows(db, order_id)
    if switched == "never_on":
        monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
        _sql_ok(
            db,
            "DELETE FROM public.notification_outbox "
            f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
        )
        real = _SqlQuery.execute
        failures = [APIError({"code": "57014", "message": "statement timeout"})]

        def execute(query: _SqlQuery) -> SimpleNamespace:
            looks_up = any("order_delivered_report:" in w for w in query._where)
            if looks_up and failures:
                raise failures.pop()
            return real(query)

        monkeypatch.setattr(_SqlQuery, "execute", execute)
    email = _Provider(_RATE_LIMITED) if switched != "never_on" else _Provider()
    _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    if switched == "off_before_the_retry":
        monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    for _ in "ab":
        _retry_now(db)
        _run(_worker(db, email))
    report = delivered_email.DELIVERED_REPORT_TEMPLATE
    assert (
        email.calls
        == {
            "never_on": ["order_delivered"],
            "on": [report, report],
            "off_before_the_retry": [report, "order_delivered"],
        }[switched]
    )


@pytest.mark.usefixtures("switch_on")
def test_an_outage_restarts_the_wait(db: PgConn) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    _age_past_the_wait(db, order_id, seen_ago=delivered_email.HELD_BREAK + timedelta(minutes=1))
    _run(_worker(db, _Provider()))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"


@pytest.mark.usefixtures("switch_on")
def test_message_is_not_parked_until_staff_can_see_it(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    _age_past_the_wait(db, order_id)
    real = _SqlQuery.execute

    def execute(query: _SqlQuery) -> SimpleNamespace:
        if query._table == "audit_log" and query._insert is not None:
            raise APIError({"code": "57014", "message": "statement timeout"})
        return real(query)

    monkeypatch.setattr(_SqlQuery, "execute", execute)
    email = _Provider()
    _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
    monkeypatch.setattr(_SqlQuery, "execute", real)
    _age_past_the_wait(db, order_id)
    _run(_worker(db, email))
    assert email.calls == []
    _assert_message_parked(db, order_id)


def _notes(db: PgConn, order_id: str, action: str) -> int:
    [count] = _sql_ok(
        db,
        "SELECT count(*) FROM public.audit_log WHERE entity_type = 'order' "
        f"AND entity_id = '{order_id}' AND action = '{action}'",
    )
    return int(count)


def _break_audit_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    real = _SqlQuery.execute

    def execute(query: _SqlQuery) -> SimpleNamespace:
        if query._table == "audit_log" and query._insert is not None:
            raise APIError({"code": "57014", "message": "statement timeout"})
        return real(query)

    monkeypatch.setattr(_SqlQuery, "execute", execute)


@pytest.mark.usefixtures("switch_on")
def test_uncertain_send_keeps_its_staff_entry_when_the_first_write_fails(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    email = _Provider(_UNCERTAIN)
    with monkeypatch.context() as broken:
        _break_audit_writes(broken)
        _run(_worker(db, email))
    assert _state(db, order_id)["order_delivered_report:email"][0] == "pending"
    _retry_now(db)
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE]
    status, payload = _state(db, order_id)["order_delivered_report:email"]
    assert (status, payload.get("delivery_unknown")) == ("failed", True)
    assert _staff_notes(db, order_id) == 1


@pytest.mark.usefixtures("switch_on")
def test_a_parked_entry_is_corrected_when_the_email_went(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    _age_past_the_wait(db, order_id)
    email = _Provider()
    with monkeypatch.context() as broken:
        broken.setattr(NotificationDispatcher, "mark_failed", lambda *args, **kwargs: False)
        _run(_worker(db, email))
    _retry_now(db)
    _run(_worker(db, email))  # the report goes
    _retry_now(db)
    _run(_worker(db, email))
    assert email.calls == [delivered_email.DELIVERED_REPORT_TEMPLATE]
    status, payload = _state(db, order_id)["order_delivered:whatsapp"]
    assert payload["suppression_reason"] == "delivered_email_already_queued"
    assert _notes(db, order_id, delivered_email.MESSAGE_PARKED_ACTION) == 1
    assert _notes(db, order_id, delivered_email.MESSAGE_NOT_NEEDED_ACTION) == 1


@pytest.mark.usefixtures("switch_on")
def test_a_run_out_that_could_not_be_saved_survives_an_outage(
    db: PgConn, monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    _age_past_the_wait(db, order_id)
    real = _SqlQuery.execute

    def execute(query: _SqlQuery) -> SimpleNamespace:
        update = getattr(query, "_update", None)
        if query._table == "notification_outbox" and update and set(update) == {"payload"}:
            raise APIError({"code": "57014", "message": "statement timeout"})
        return real(query)

    email = _Provider()
    with monkeypatch.context() as broken:
        broken.setattr(_SqlQuery, "execute", execute)
        with pytest.raises(APIError):
            _run(_worker(db, email))
    # The stored wait is old and far from its limit, and nothing looked for a long time.
    now = datetime.now(UTC)
    stale = {
        "since": (now - timedelta(hours=4)).isoformat(),
        "seen": (now - timedelta(hours=3)).isoformat(),
    }
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = NULL, "
        f"payload = payload || {_lit({delivered_email.HELD_KEY: stale})}::jsonb "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
    )
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET status = 'failed' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _run(_worker(db, email))
    assert email.calls == []
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
@pytest.mark.parametrize("report", ["sent", "uncertain"])
def test_a_parked_entry_is_corrected_only_for_a_known_send(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, report: str
) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    _age_past_the_wait(db, order_id)
    email = _Provider(_SENT if report == "sent" else _UNCERTAIN)
    with monkeypatch.context() as broken:
        broken.setattr(NotificationDispatcher, "mark_failed", lambda *args, **kwargs: False)
        _run(_worker(db, email))
    _retry_now(db)
    _run(_worker(db, email))
    _retry_now(db)
    _run(_worker(db, email))
    corrections = _notes(db, order_id, delivered_email.MESSAGE_NOT_NEEDED_ACTION)
    assert corrections == (1 if report == "sent" else 0)


@pytest.mark.usefixtures("switch_on")
def test_a_parked_entry_holds_the_message_on_whatsapp_too(db: PgConn) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET next_retry_at = now() + interval '1 day' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    now = datetime.now(UTC)
    stale = {
        "since": (now - timedelta(hours=4)).isoformat(),
        "seen": (now - timedelta(hours=3)).isoformat(),
    }
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET payload = payload || "
        f"{_lit({delivered_email.HELD_KEY: stale})}::jsonb "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
    )
    [row] = _sql_ok(
        db,
        "SELECT row_to_json(t)::text FROM public.notification_outbox t "
        f"WHERE dedupe_key = 'order_delivered:{order_id}:whatsapp'",
    )
    assert delivered_email.record_parked_message(_client(db), order_id, json.loads(row)["id"])
    email, whatsapp = _Provider(), _Provider()
    _run(_worker(db, email, whatsapp=whatsapp))
    assert (email.calls, whatsapp.calls) == ([], [])
    _assert_message_parked(db, order_id)


@pytest.mark.usefixtures("switch_on")
def test_another_message_of_a_parked_order_is_not_sent_by_whatsapp(db: PgConn) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET status = 'failed' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    assert delivered_email.record_parked_message(_client(db), order_id, "another-row")
    email, whatsapp = _Provider(), _Provider()
    _run(_worker(db, email, whatsapp=whatsapp))
    assert (email.calls, whatsapp.calls) == ([], [])
    status, payload = _state(db, order_id)["order_delivered:whatsapp"]
    assert (status, payload["failure_reason"]) == ("failed", "delivered_email_still_pending")


@pytest.mark.parametrize("live_whatsapp", [False, True], ids=["email", "whatsapp"])
def test_an_unreadable_parked_record_holds_the_message_when_switched_off(
    db: PgConn, monkeypatch: pytest.MonkeyPatch, switch_on: None, live_whatsapp: bool
) -> None:
    order_id = _delivered(db)
    _sql_ok(
        db,
        "UPDATE public.notification_outbox SET status = 'failed' "
        f"WHERE dedupe_key = 'order_delivered_report:{order_id}:email'",
    )
    _sla_watch_row(db, order_id)
    monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    real = _SqlQuery.execute

    def execute(query: _SqlQuery) -> SimpleNamespace:
        if query._table == "audit_log":
            raise APIError({"code": "57014", "message": "statement timeout"})
        return real(query)

    monkeypatch.setattr(_SqlQuery, "execute", execute)
    email, whatsapp = _Provider(), _Provider()
    _run(_worker(db, email, whatsapp=whatsapp if live_whatsapp else None))
    assert (email.calls, whatsapp.calls) == ([], [])
    assert _state(db, order_id)["order_delivered:whatsapp"][0] == "pending"
