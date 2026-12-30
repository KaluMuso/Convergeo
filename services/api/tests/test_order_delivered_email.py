"""Buyer email on delivery: off by default, once per goods order, true deadline, never doubled."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from app.routers import order_confirmation, vendor_orders
from app.services.escrow import release
from app.services.notifications import dispatcher as dispatcher_module
from app.services.notifications import lifecycle
from app.services.notifications.adapters.email import render_email_html, render_email_plain_text
from app.services.notifications.staff_alert import DELIVERED_MESSAGE_ALERT
from app.services.orders import delivered_email
from app.services.orders.events import emit_order_lifecycle
from app.services.returns import lane1
from postgrest.exceptions import APIError
from tests.test_event_wiring import CUSTOMER_ID, ORDER_ID, _FakeClient, _FakeTable, _outbox
from tests.test_notification_inventory import _Client, _dispatcher, _Table

TEMPLATE = delivered_email.DELIVERED_REPORT_TEMPLATE


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true")
    monkeypatch.setenv("PUBLIC_SITE_URL", "https://shop.example")
    _release_hours(monkeypatch, 48)


def _release_hours(monkeypatch: pytest.MonkeyPatch, hours: int) -> None:
    def read(key: str, _default: int) -> int:
        assert key == "release_after_delivered_hours"
        return hours

    monkeypatch.setattr(release, "_read_config_int", read)


def _orders(*kinds: str, delivered_at: str | None = "2026-12-25T21:30:59+00:00") -> _FakeClient:
    client = _FakeClient()
    for name in ("orders", "order_items", "order_events"):
        client.tables[name] = _FakeTable()
    client.tables["orders"].rows.append(
        {"id": ORDER_ID, "customer_id": CUSTOMER_ID, "fulfilment": "delivery"}
    )
    client.tables["order_items"].rows.extend(
        {"id": f"item-{n}", "order_id": ORDER_ID, "item_kind": kind} for n, kind in enumerate(kinds)
    )
    if delivered_at:
        client.tables["order_events"].rows.append(
            {"order_id": ORDER_ID, "to_status": "delivered", "created_at": delivered_at}
        )
    return client


def _deliver(client: Any) -> None:
    lifecycle.notify_order_transition(ORDER_ID, "delivered", client=client)


def _email_outbox(client: Any) -> list[dict[str, Any]]:
    return [row for row in _outbox(client) if row.get("channel") == "email"]


def _whatsapp_outbox(client: Any) -> list[dict[str, Any]]:
    return [row for row in _outbox(client) if row.get("channel") == "whatsapp"]


@pytest.mark.parametrize("value", [None, "", "false", "1", "yes"])
def test_off_by_default_reads_and_queues_nothing(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    else:
        monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, value)

    def no_client(_client: Any) -> Any:
        raise AssertionError("client used while the switch is off")

    monkeypatch.setattr(lifecycle, "_service_client", no_client)
    client = _orders("product")
    _deliver(client)
    assert _outbox(client) == []


def test_goods_order_queues_one_email_even_when_retried() -> None:
    client = _orders("product", "product")
    _deliver(client)
    _deliver(client)
    [row] = _email_outbox(client)
    assert row["dedupe_key"] == f"order_delivered_report:{ORDER_ID}:email"
    assert (row["channel"], row["template"]) == ("email", TEMPLATE)
    assert row["payload"]["recipient_id"] == CUSTOMER_ID
    assert row["payload"]["report_deadline"] == "2026-12-27T21:30:59+00:00"
    # Transition path now queues WhatsApp once; this module only asserts on email rows above.
    assert len(_whatsapp_outbox(client)) == 1


@pytest.mark.parametrize("kinds", [(), ("ticket",), ("service_deposit",), ("service_balance",)])
def test_tickets_and_services_get_no_email(kinds: tuple[str, ...]) -> None:
    client = _orders(*kinds)
    _deliver(client)
    assert _email_outbox(client) == []
    assert [row["template"] for row in _whatsapp_outbox(client)] == ["order_delivered"]


@pytest.mark.parametrize(("release_hours", "expected"), [(24, 24), (48, 48), (72, 48)])
def test_deadline_is_the_earlier_of_report_window_and_release(
    monkeypatch: pytest.MonkeyPatch, release_hours: int, expected: int
) -> None:
    _release_hours(monkeypatch, release_hours)
    assert delivered_email.report_window_hours() == expected


def test_both_report_windows_agree() -> None:
    assert order_confirmation.REPORT_WINDOW_HOURS == lane1.REPORT_WINDOW_HOURS


@pytest.mark.parametrize("delivered_at", [None, "not a date"])
def test_no_email_without_a_true_deadline(delivered_at: str | None) -> None:
    client = _orders("product", delivered_at=delivered_at)
    _deliver(client)  # logged, never raised into the transition
    assert _email_outbox(client) == []
    assert [row["template"] for row in _whatsapp_outbox(client)] == ["order_delivered"]


def test_broken_database_never_reaches_the_transition() -> None:
    class Broken:
        def table(self, _name: str) -> Any:
            raise RuntimeError("db down")

    _deliver(Broken())


@pytest.mark.parametrize("locale", ["en", "bem", "nya"])
def test_email_states_lusaka_deadline_and_links_to_the_report_form(locale: str) -> None:
    client = _orders("product")
    _deliver(client)
    payload = _email_outbox(client)[0]["payload"]
    subject, body, _, _ = render_email_html(TEMPLATE, locale=locale, payload=payload)
    assert subject == "[Convergeo Order] Your Convergeo order DDDDDDDD was delivered"
    # 21:30 UTC is 23:30 in Lusaka.
    assert "by Sunday 27 December 2026, 23:30 (Lusaka time)" in body
    url = f"https://shop.example/en/account/orders/{ORDER_ID}#report-problem-heading"
    assert f'<a href="{url}">report a problem</a>' in body
    item_id = client.tables["order_items"].rows[0].get("id")
    returns = f"https://shop.example/en/account/orders/{ORDER_ID}/return?item={item_id}"
    assert f'<a href="{returns}">Request a return</a>' in body
    assert "Order not delivered" in body
    assert "at least one photo" in body
    text = render_email_plain_text(TEMPLATE, locale=locale, payload=payload)
    assert url in text and returns in text


def test_each_item_gets_its_own_return_link_and_gifts_get_none() -> None:
    client = _orders("product")
    lines = client.tables["order_items"].rows
    first = lines[0]
    lines[:] = [
        {**first, "id": "a", "title_snapshot": "Kettle <2L>"},
        {**first, "id": "b", "title_snapshot": "Iron"},
        {**first, "id": "g", "title_snapshot": "Free mug", "is_offer_gift": True},
    ]
    _deliver(client)
    _, body, _, _ = render_email_html(TEMPLATE, payload=_email_outbox(client)[0]["payload"])
    assert "?item=a" in body and "Request a return: Kettle &lt;2L&gt;" in body
    assert "?item=b" in body and "Request a return: Iron" in body
    assert "?item=g" not in body and "Free mug" not in body


def test_pickup_order_says_collected() -> None:
    client = _orders("product")
    client.tables["orders"].rows[0]["fulfilment"] = "pickup"
    _deliver(client)
    subject, body, _, _ = render_email_html(TEMPLATE, payload=_email_outbox(client)[0]["payload"])
    assert subject.endswith("was collected")
    assert "was collected" in body


def test_link_targets_exist_in_the_customer_app() -> None:
    from pathlib import Path

    orders = Path(__file__).resolve().parents[3] / "apps/customer/app/[locale]/account/orders"
    assert (orders / "[id]/return/page.tsx").is_file()

    components = (
        Path(__file__).resolve().parents[3]
        / "apps/customer/app/[locale]/account/orders/[id]/_components"
    )
    shared = components / "report-problem-shared.ts"
    page = components / "report-problem.tsx"
    anchor = delivered_email.REPORT_FORM_ANCHOR
    assert (
        f'REPORT_PROBLEM_HEADING_ID = "{anchor}"' in shared.read_text()
        and "REPORT_PROBLEM_HEADING_ID" in page.read_text()
    )


# --- dispatcher: together with the WhatsApp "delivered" row of the SLA watch -------------


def _row(channel: str, template: str) -> dict[str, Any]:
    event = "order_delivered_report" if template == TEMPLATE else "order_delivered"
    return {
        "id": f"row-{channel}",
        "dedupe_key": f"{event}:{ORDER_ID}:{channel}",
        "channel": channel,
        "template": template,
        "payload": {"order_id": ORDER_ID, "recipient_id": "cust-1"},
        "status": "pending",
        "attempts": 0,
        "next_retry_at": None,
        "updated_at": "v0",
    }


async def _dispatch(
    rows: list[dict[str, Any]], live: frozenset[str], prefs: dict[str, Any] | None = None
) -> tuple[_Client, list[str], list[str]]:
    client = _Client()
    # No flag row: WhatsApp does not need a recorded opt-in. (A flag that cannot be read does.)
    client.tables["feature_flags"] = []
    client.tables["profiles"][0]["notif_prefs"] = prefs or {}
    client.tables["notification_outbox"].extend(rows)
    dispatcher, adapters = _dispatcher(client, live)
    await dispatcher.run_batch()
    return (
        client,
        [str(m.template) for m in adapters["email"].sent],
        [str(m.template) for m in adapters["whatsapp"].sent],
    )


@pytest.mark.asyncio
async def test_whatsapp_off_sends_one_email_not_two() -> None:
    client, email, whatsapp = await _dispatch(
        [_row("email", TEMPLATE), _row("whatsapp", "order_delivered")], frozenset({"email"})
    )
    assert (email, whatsapp) == ([TEMPLATE], [])
    generic = client.tables["notification_outbox"][1]
    assert generic["payload"]["suppression_reason"] == "delivered_email_already_queued"
    assert client.tables["in_app_notifications"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("to_status, expected", [("delivered", []), ("shipped", ["shipped"])])
async def test_vendor_status_change_to_delivered_is_not_a_second_email(
    to_status: str, expected: list[str]
) -> None:
    status_row = _row("whatsapp", "order_status_changed")
    status_row["dedupe_key"] = f"order-status-changed:{ORDER_ID}:{to_status}:whatsapp"
    status_row["payload"] = {**status_row["payload"], "to_status": to_status}
    _, email, _ = await _dispatch([_row("email", TEMPLATE), status_row], frozenset({"email"}))
    assert email == [TEMPLATE, *["order_status_changed"] * len(expected)]


@pytest.mark.asyncio
async def test_fallback_email_row_for_a_status_change_is_not_a_second_email() -> None:
    fallback = _row("email", "order_status_changed")
    fallback["id"] = "row-fallback"
    fallback["dedupe_key"] = f"order-status-changed:{ORDER_ID}:delivered:email"
    fallback["payload"] = {**fallback["payload"], "to_status": "delivered"}
    _, email, _ = await _dispatch([_row("email", TEMPLATE), fallback], frozenset({"email"}))
    assert email == [TEMPLATE]


@pytest.mark.parametrize(
    "status, payload, counts",
    [
        ("pending", {}, None),
        ("sent", {}, True),
        ("sent", {"_suppressed": True}, False),
        ("failed", {}, False),
        ("failed", {"failure_reason": "resend_http_422"}, False),
        ("failed", {"delivery_unknown": True}, True),
    ],
)
def test_only_an_email_that_can_reach_the_buyer_replaces_the_generic_one(
    status: str, payload: dict[str, Any], counts: bool | None
) -> None:
    client = _Client()
    row = {**_row("email", TEMPLATE), "status": status, "payload": payload}
    client.tables["notification_outbox"].append(row)
    assert delivered_email.delivered_email_queued(client, ORDER_ID) is counts


@pytest.mark.asyncio
async def test_whatsapp_live_keeps_its_own_message() -> None:
    _, email, whatsapp = await _dispatch(
        [_row("email", TEMPLATE), _row("whatsapp", "order_delivered")],
        frozenset({"whatsapp", "email"}),
    )
    assert (email, whatsapp) == ([TEMPLATE], ["order_delivered"])


@pytest.mark.asyncio
async def test_generic_email_still_goes_out_when_ours_was_never_queued() -> None:
    _, email, _ = await _dispatch([_row("whatsapp", "order_delivered")], frozenset({"email"}))
    assert email == ["order_delivered"]


@pytest.mark.asyncio
async def test_email_opt_out_never_turns_into_a_whatsapp_message() -> None:
    _, email, whatsapp = await _dispatch(
        [_row("email", TEMPLATE)],
        frozenset({"whatsapp", "email"}),
        {"email": False, "whatsapp": True},
    )
    assert (email, whatsapp) == ([], [])


def test_lookup_error_does_not_drop_the_generic_message() -> None:
    class Broken:
        def table(self, _name: str) -> Any:
            raise RuntimeError("db down")

    assert delivered_email.delivered_email_queued(Broken(), ORDER_ID) is None


@pytest.mark.asyncio
async def test_generic_email_waits_while_ours_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(dispatcher_module, "delivered_email_queued", lambda *_a: None)
    client, email, _ = await _dispatch([_row("whatsapp", "order_delivered")], frozenset({"email"}))
    assert email == []
    assert client.tables["notification_outbox"][0]["status"] == "pending"


class _NoAuditLog(_Client):
    def table(self, name: str) -> _Table:
        if name == "audit_log":
            raise RuntimeError("audit log down")
        return super().table(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "sms", "email"])
@pytest.mark.parametrize("on", [False, True])
async def test_an_unreadable_audit_log_does_not_hold_an_order_that_never_had_the_email(
    channel: str, on: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true" if on else "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    client, _, _ = await _dispatch(
        [_row(channel, "order_delivered")], frozenset({"whatsapp", "sms", "email"})
    )
    status = client.tables["notification_outbox"][0]["status"]
    assert status == ("pending" if on else "sent")


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "email"])
async def test_an_old_wait_on_such_an_order_does_not_hold_it_either(
    channel: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    row = _row(channel, "order_delivered")
    row["payload"][delivered_email.HELD_KEY] = {
        "since": "2026-12-01T00:00:00+00:00",
        "seen": "2026-12-01T03:00:00+00:00",
    }
    client, _, _ = await _dispatch([row], frozenset({"whatsapp", "email"}))
    saved = client.tables["notification_outbox"][0]
    assert saved["status"] == "sent"
    assert delivered_email.HELD_KEY not in saved["payload"]


@pytest.mark.asyncio
async def test_with_the_email_off_an_order_that_had_one_still_waits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    report = {**_row("email", TEMPLATE), "status": "failed"}
    client, email, _ = await _dispatch(
        [report, _row("whatsapp", "order_delivered")], frozenset({"email"})
    )
    assert email == []
    assert client.tables["notification_outbox"][1]["status"] == "pending"


# --- an audit log that stays unreadable: a time limit and an alert, both switch positions ----


def _held_for(row: dict[str, Any], waited: timedelta) -> dict[str, Any]:
    now = datetime.now(UTC)
    row["payload"][delivered_email.HELD_KEY] = {
        "since": (now - waited).isoformat(),
        "seen": now.isoformat(),
    }
    return row


def _alerts(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if getattr(r, "alert", None) == DELIVERED_MESSAGE_ALERT
    ]


def _report(status: str, **payload: Any) -> dict[str, Any]:
    # A still-pending one is not due yet, so the batch leaves it as it is.
    row = {**_row("email", TEMPLATE), "id": "row-report", "status": status}
    row["next_retry_at"] = "2099-01-01T00:00:00+00:00" if status == "pending" else None
    row["payload"] = {**row["payload"], **payload}
    return row


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "sms", "email"])
async def test_within_the_limit_the_message_waits_and_keeps_its_own_clock(
    channel: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    client, _, _ = await _dispatch(
        [_row(channel, "order_delivered")], frozenset({"whatsapp", "sms", "email"})
    )
    saved = client.tables["notification_outbox"][0]
    assert saved["status"] == "pending"
    assert delivered_email.HELD_KEY in saved["payload"]
    assert _alerts(caplog) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "sms", "email"])
@pytest.mark.parametrize(
    ("on", "report"),
    [(True, []), (True, [_report("failed")]), (False, [_report("failed")])],
    ids=["on-never-queued", "on-refused", "off-refused"],
)
async def test_past_the_limit_a_message_whose_email_did_not_go_is_sent_with_an_alert(
    channel: str,
    on: bool,
    report: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true" if on else "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    message = _held_for(_row(channel, "order_delivered"), timedelta(hours=3))
    client, _, _ = await _dispatch(
        [*copy.deepcopy(report), message], frozenset({"whatsapp", "sms", "email"})
    )
    saved = client.tables["notification_outbox"][-1]
    assert saved["status"] == "sent"
    assert not saved["payload"].get("_suppressed")
    assert delivered_email.HELD_KEY not in saved["payload"]
    assert len(_alerts(caplog)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["whatsapp", "sms", "email"])
@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize(
    "report",
    [
        _report("sent"),
        _report("failed", delivery_unknown=True),
        _report("pending"),
    ],
    ids=["sent", "maybe-sent", "in-flight"],
)
async def test_past_the_limit_a_message_whose_email_may_have_gone_is_parked(
    channel: str,
    on: bool,
    report: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true" if on else "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    message = _held_for(_row(channel, "order_delivered"), timedelta(hours=3))
    message["id"] = "row-message"
    message["dedupe_key"] = f"order_delivered:{ORDER_ID}:{channel}-message"
    client = _NoAuditLog()
    client.tables["feature_flags"] = []
    client.tables["notification_outbox"].extend([copy.deepcopy(report), message])
    dispatcher, adapters = _dispatcher(client, frozenset({"whatsapp", "sms", "email"}))
    await dispatcher.run_batch()
    saved = client.tables["notification_outbox"][1]
    assert saved["status"] == "failed"
    assert saved["payload"]["failure_reason"] == delivered_email.PARKED_REASON
    assert not [m for a in adapters.values() for m in a.sent if m.template == "order_delivered"]
    assert len(_alerts(caplog)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("readable", [False, True])
async def test_a_message_parked_without_a_note_still_holds_the_others_of_the_order(
    readable: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not readable:
        monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    parked = {**_row("sms", "order_delivered"), "status": "failed"}
    parked["payload"]["failure_reason"] = delivered_email.PARKED_REASON
    message = _row("whatsapp", "order_delivered")
    if not readable:
        _held_for(message, timedelta(hours=3))
    client, _, whatsapps = await _dispatch([parked, message], frozenset({"whatsapp"}))
    assert whatsapps == []
    assert client.tables["notification_outbox"][1]["status"] == "failed"


@pytest.mark.asyncio
async def test_a_message_still_being_parked_holds_the_others_of_the_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    # Marked for parking, but a later write failed, so it is still pending and not due yet.
    parking = _held_for(_row("sms", "order_delivered"), timedelta(hours=3))
    parking["payload"][delivered_email.HELD_KEY][delivered_email.PARKING_MARK] = "1"
    parking["next_retry_at"] = "2099-01-01T00:00:00+00:00"
    message = _held_for(_row("whatsapp", "order_delivered"), timedelta(hours=3))
    client, _, whatsapps = await _dispatch([parking, message], frozenset({"whatsapp"}))
    assert whatsapps == []
    assert client.tables["notification_outbox"][1]["status"] == "failed"


@pytest.mark.asyncio
@pytest.mark.parametrize("marked", [False, True])
async def test_with_the_email_off_a_parked_order_still_waits_and_parks_the_next(
    marked: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "false")
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    message = _held_for(_row("email", "order_delivered"), timedelta(hours=3))
    others: list[dict[str, Any]] = []
    if marked:
        message["payload"][delivered_email.HELD_KEY][delivered_email.PARKING_MARK] = "1"
    else:
        parked = {**_row("sms", "order_delivered"), "status": "failed"}
        parked["payload"]["failure_reason"] = delivered_email.PARKED_REASON
        others = [parked]
    client, email, _ = await _dispatch([*others, message], frozenset({"email"}))
    assert email == []
    assert client.tables["notification_outbox"][-1]["status"] == "failed"


class _ReadOnlyAuditTable(_Table):
    def execute(self) -> SimpleNamespace:
        if self._op == "insert":
            raise RuntimeError("audit log refuses writes")
        return super().execute()


class _ReadOnlyAudit(_Client):
    def table(self, name: str) -> _Table:
        if name == "audit_log":
            return _ReadOnlyAuditTable(self.tables[name])
        return super().table(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("on", [False, True])
@pytest.mark.parametrize(
    ("waited", "status"),
    [(timedelta(hours=2, minutes=10), "pending"), (timedelta(hours=3), "failed")],
)
async def test_an_audit_log_that_refuses_writes_delays_parking_only_so_long(
    on: bool,
    waited: timedelta,
    status: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV, "true" if on else "false")
    monkeypatch.setitem(globals(), "_Client", _ReadOnlyAudit)
    message = _held_for(_row("whatsapp", "order_delivered"), waited)
    client, _, whatsapps = await _dispatch([_report("pending"), message], frozenset({"whatsapp"}))
    assert client.tables["notification_outbox"][1]["status"] == status
    assert whatsapps == []
    assert len(_alerts(caplog)) == (1 if status == "failed" else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize("readable", [False, True])
@pytest.mark.parametrize("parked_is_the_vendors", [False, True])
async def test_the_watch_and_vendor_messages_of_an_order_see_each_others_parking(
    readable: bool, parked_is_the_vendors: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not readable:
        monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    watch = _row("sms", "order_delivered")
    vendor = _row("whatsapp", "order_status_changed")
    vendor["dedupe_key"] = f"order-status-changed:{ORDER_ID}:delivered:whatsapp"
    vendor["payload"]["to_status"] = "delivered"
    parked, message = (vendor, watch) if parked_is_the_vendors else (watch, vendor)
    parked["status"] = "failed"
    parked["payload"]["failure_reason"] = delivered_email.PARKED_REASON
    message["id"] = "row-message"
    if not readable:
        _held_for(message, timedelta(hours=3))
    client, emails, whatsapps = await _dispatch([parked, message], frozenset({"whatsapp", "sms"}))
    assert emails == [] and whatsapps == []
    assert client.tables["notification_outbox"][1]["status"] == "failed"


@pytest.mark.asyncio
async def test_a_row_already_chosen_for_parking_is_not_sent_when_the_log_goes_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(globals(), "_Client", _NoAuditLog)
    message = _held_for(_row("whatsapp", "order_delivered"), timedelta(hours=3))
    message["payload"][delivered_email.HELD_KEY][delivered_email.PARKING_MARK] = "1"
    client, _, whatsapps = await _dispatch([_report("failed"), message], frozenset({"whatsapp"}))
    assert whatsapps == []
    assert client.tables["notification_outbox"][1]["status"] == "failed"


# --- every real producer of a "delivered" message, switch off and on ----------------------


class _Outbox(_Table):
    """The outbox columns the database fills in, and its UNIQUE(dedupe_key)."""

    def execute(self) -> SimpleNamespace:
        if self._op == "insert":
            if any(row["dedupe_key"] == self._payload["dedupe_key"] for row in self.rows):
                raise APIError({"code": "23505", "message": "duplicate key"})
            defaults = {"id": f"row-{len(self.rows)}", "attempts": 0, "next_retry_at": None}
            self._payload = {**defaults, **self._payload}
        return super().execute()


class _DayClient(_Client):
    def table(self, name: str) -> _Table:
        if name not in self.tables:
            self.tables[name] = []
        if name == "notification_outbox":
            return _Outbox(self.tables[name])
        return super().table(name)


def _delivery_day(order: str) -> _Client:
    """Mark one goods order delivered and let all three producers queue what they queue."""
    client = _DayClient()
    client.tables["feature_flags"] = []
    client.tables["orders"].append(
        {"id": order, "customer_id": "cust-1", "vendor_id": "ven-1", "fulfilment": "delivery"}
    )
    client.tables["order_items"] = [{"id": "i1", "order_id": order, "item_kind": "product"}]
    client.tables["order_events"] = [
        {"order_id": order, "to_status": "delivered", "created_at": "2026-12-25T21:30:59+00:00"}
    ]
    return client


def _produce(client: _Client, order: str) -> None:
    # The transition itself (this email), then the vendor's status message, then the SLA watch.
    _deliver(client)
    vendor_orders._enqueue_status_notification(
        SimpleNamespace(client=client),
        order_id=order,
        customer_id="cust-1",
        from_status="shipped",
        to_status="delivered",
        note="",
        fulfilment="delivery",
    )
    emit_order_lifecycle(
        client,
        event="order_delivered",
        order_row={"id": order, "customer_id": "cust-1", "vendor_id": "ven-1"},
        extra={"order_reference": "DDDDDDDD"},
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "switch, live, opt_in_needed, emails, whatsapps",
    [
        # Off: exactly the two messages a delivery sends today, on whichever channel is live.
        (False, {"email"}, False, ["order_delivered", "order_status_changed"], []),
        (False, {"whatsapp", "email"}, False, [], ["order_delivered", "order_status_changed"]),
        (False, {"whatsapp", "email"}, True, ["order_delivered", "order_status_changed"], []),
        # On, buyer reached by email: the report email replaces both, so they get one email.
        (True, {"email"}, False, [TEMPLATE], []),
        (True, {"whatsapp", "email"}, True, [TEMPLATE], []),
        # On, buyer reached by WhatsApp: its two messages are untouched, the email is added.
        (
            True,
            {"whatsapp", "email"},
            False,
            [TEMPLATE],
            ["order_delivered", "order_status_changed"],
        ),
    ],
)
async def test_every_delivered_message_with_the_switch_off_and_on(
    monkeypatch: pytest.MonkeyPatch,
    switch: bool,
    live: set[str],
    opt_in_needed: bool,
    emails: list[str],
    whatsapps: list[str],
) -> None:
    if not switch:
        monkeypatch.delenv(delivered_email.ORDER_DELIVERED_EMAIL_ENV)
    client = _delivery_day(ORDER_ID)
    if opt_in_needed:  # and this buyer never opted in to WhatsApp
        client.tables["feature_flags"].append({"flag": "whatsapp_opt_in_required", "enabled": True})
    dispatcher, adapters = _dispatcher(client, frozenset(live))
    for _ in range(3):  # retried transition and extra watch ticks send nothing more
        _produce(client, ORDER_ID)
        await dispatcher.run_batch()

    assert sorted(str(m.template) for m in adapters["email"].sent) == sorted(emails)
    assert sorted(str(m.template) for m in adapters["whatsapp"].sent) == sorted(whatsapps)
    assert adapters["sms"].sent == []
    rows = client.tables["notification_outbox"]
    assert len(rows) == (3 if switch else 2)
    suppressed = [row for row in rows if row["payload"].get("_suppressed")]
    pending_delivered = [
        row
        for row in rows
        if row["template"] == "order_delivered"
        and row["channel"] == "whatsapp"
        and row["status"] == "pending"
    ]
    held_back = suppressed + [r for r in pending_delivered if r not in suppressed]
    # Report email on: vendor status is suppressed and transition WhatsApp waits (not doubled).
    assert len(held_back) == (2 if switch and not whatsapps else 0)
