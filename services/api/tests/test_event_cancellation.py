"""D3 + Prompt G: organiser event cancellation -> refund jobs + buyer/holder notices."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.routers.organiser_events import _notify_schedule_change
from app.services.escrow.event_release import MASS_REFUND_FLAG_ACTION
from app.services.events.cancellation import EVENT_CANCELLED_EVENT, process_event_cancellation

EVENT_ID = "e9000000-0000-0000-0000-000000000001"
INSTANCE_ID = "e9000000-0000-0000-0000-0000000000a1"
ORDER_ID = "e9000000-0000-0000-0000-0000000000b1"
ORDER_ITEM_ID = "e9000000-0000-0000-0000-0000000000c1"
GROUP_ID = "e9000000-0000-0000-0000-0000000000d1"
BUYER_ID = "e9000000-0000-0000-0000-0000000000e1"
HOLDER_ID = "e9000000-0000-0000-0000-0000000000f1"
INSTANCE_STARTS_AT = "2026-08-15T18:00:00+00:00"


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._filters: list[tuple[str, str, Any]] = []
        self._op: str | None = None
        self._payload: dict[str, Any] | None = None
        self._order_column: str | None = None
        self._limit: int | None = None

    def select(self, *_a: Any, **_k: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        self._filters.append(("in", column, list(values)))
        return self

    def gt(self, column: str, value: Any) -> _Query:
        raise AssertionError("one page is enough for these rows")

    def order(self, column: str, *_a: Any, **_k: Any) -> _Query:
        self._order_column = column
        return self

    def limit(self, count: int) -> _Query:
        self._limit = count
        return self

    def insert(self, payload: dict[str, Any]) -> _Query:
        self._op = "insert"
        self._payload = payload
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            if op == "eq" and row.get(column) != value:
                return False
            if op == "in" and row.get(column) not in set(value):
                return False
        return True

    def _sorted_rows(self) -> list[dict[str, Any]]:
        rows = [r for r in self._rows if self._match(r)]
        order_column = self._order_column
        if order_column is not None:
            rows = sorted(rows, key=lambda row: str(row.get(order_column) or ""))
        if self._limit is not None:
            rows = rows[: self._limit]
        return rows

    def execute(self) -> MagicMock:
        if self._op == "insert":
            assert self._payload is not None
            row = dict(self._payload)
            dedupe_key = row.get("dedupe_key")
            if isinstance(dedupe_key, str):
                for existing in self._rows:
                    if existing.get("dedupe_key") == dedupe_key:
                        return MagicMock(data=[])
            self._rows.append(row)
            return MagicMock(data=[row])
        return MagicMock(data=self._sorted_rows())


class _Table:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, *a: Any, **k: Any) -> _Query:
        return _Query(self.rows).select(*a, **k)

    def insert(self, payload: dict[str, Any]) -> _Query:
        return _Query(self.rows).insert(payload)


class _Client:
    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self.tables = {name: _Table(rows) for name, rows in tables.items()}

    def table(self, name: str) -> _Table:
        return self.tables.setdefault(name, _Table([]))


class _Service:
    def __init__(self, client: _Client) -> None:
        self.client = client


def _seeded(*, paid: bool = True, holder: bool = True) -> _Client:
    return _Client(
        {
            "event_instances": [
                {
                    "id": INSTANCE_ID,
                    "event_id": EVENT_ID,
                    "starts_at": INSTANCE_STARTS_AT,
                }
            ],
            "order_item_tickets": [{"order_item_id": ORDER_ITEM_ID, "instance_id": INSTANCE_ID}],
            "order_items": [{"id": ORDER_ITEM_ID, "order_id": ORDER_ID}],
            "orders": [{"id": ORDER_ID, "customer_id": BUYER_ID, "checkout_group_id": GROUP_ID}],
            "payments": [
                {"checkout_group_id": GROUP_ID, "status": "success" if paid else "failed"}
            ],
            "tickets": (
                [{"holder_user_id": HOLDER_ID, "status": "issued", "instance_id": INSTANCE_ID}]
                if holder
                else []
            ),
            "audit_log": [],
            "notification_outbox": [],
        }
    )


def _rows(client: _Client, name: str) -> list[dict[str, Any]]:
    return client.tables[name].rows


def test_cancellation_flags_paid_order_and_notifies_buyer_and_holder() -> None:
    client = _seeded()
    with (
        patch(
            "app.services.events.cancellation.organiser_cancel_refund_amount_ngwee",
            return_value=25_000,
        ),
        patch(
            "app.services.events.cancellation.enqueue_organiser_cancel_refund_job",
            return_value=True,
        ) as enqueue_mock,
    ):
        result = process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")

    enqueue_mock.assert_called_once()
    flags = _rows(client, "audit_log")
    assert len(flags) == 1
    assert flags[0]["action"] == MASS_REFUND_FLAG_ACTION
    assert flags[0]["entity_id"] == ORDER_ID

    outbox = _rows(client, "notification_outbox")
    recipients = {row["payload"]["recipient_id"] for row in outbox}
    assert recipients == {BUYER_ID, HOLDER_ID}
    assert all(row["template"] == "event_cancelled" for row in outbox)
    assert all(EVENT_CANCELLED_EVENT in row["dedupe_key"] for row in outbox)
    assert all("todo" not in row["payload"] for row in outbox)

    buyer_row = next(row for row in outbox if row["payload"]["recipient_id"] == BUYER_ID)
    assert buyer_row["payload"]["event_title"] == "Jazz"
    assert buyer_row["payload"]["event_date"] == "15 Aug 2026, 20:00 Lusaka time"
    assert buyer_row["payload"]["refund_status"] == "queued"
    assert "refund" in buyer_row["payload"]["refund_detail"].lower()
    assert "queued automatically" in buyer_row["payload"]["refund_detail"].lower()

    holder_row = next(row for row in outbox if row["payload"]["recipient_id"] == HOLDER_ID)
    assert holder_row["payload"]["refund_status"] == "none"

    assert result.orders_flagged == 1
    assert result.jobs_enqueued == 1
    assert result.recipients_notified == 2


def test_voided_holder_is_still_notified_after_database_cancellation() -> None:
    client = _seeded()
    client.tables["tickets"].rows[0]["status"] = "void"

    with (
        patch(
            "app.services.events.cancellation.organiser_cancel_refund_amount_ngwee",
            return_value=25_000,
        ),
        patch(
            "app.services.events.cancellation.enqueue_organiser_cancel_refund_job",
            return_value=True,
        ),
    ):
        result = process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")

    recipients = {row["payload"]["recipient_id"] for row in _rows(client, "notification_outbox")}
    assert recipients == {BUYER_ID, HOLDER_ID}
    assert result.recipients_notified == 2


def test_cancellation_is_idempotent_for_refund_flags_and_outbox() -> None:
    client = _seeded()
    patches = (
        patch(
            "app.services.events.cancellation.organiser_cancel_refund_amount_ngwee",
            return_value=25_000,
        ),
        patch(
            "app.services.events.cancellation.enqueue_organiser_cancel_refund_job",
            side_effect=[True, False],
        ),
    )
    with patches[0], patches[1]:
        process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")
        second = process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")
    # No duplicate admin refund flag on re-run.
    assert len(_rows(client, "audit_log")) == 1
    assert len(_rows(client, "notification_outbox")) == 2
    assert second.orders_flagged == 0
    assert second.jobs_enqueued == 0


def test_cancellation_skips_unpaid_orders_but_still_notifies_holder() -> None:
    client = _seeded(paid=False)
    with patch(
        "app.services.events.cancellation.enqueue_organiser_cancel_refund_job",
    ) as enqueue_mock:
        result = process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")
    enqueue_mock.assert_not_called()
    assert _rows(client, "audit_log") == []  # unpaid -> no refund to queue
    assert result.orders_flagged == 0
    # The attendee is still told the event is off.
    outbox = _rows(client, "notification_outbox")
    assert len(outbox) == 1
    assert outbox[0]["template"] == "event_cancelled"
    recipients = {row["payload"]["recipient_id"] for row in outbox}
    assert recipients == {HOLDER_ID}
    assert outbox[0]["payload"]["refund_status"] == "none"


def _buyer_notice(client: _Client, **enqueue: Any) -> dict[str, Any]:
    amounts = enqueue.pop("amounts", [25_000, 25_000])
    with (
        patch(
            "app.services.events.cancellation.organiser_cancel_refund_amount_ngwee",
            side_effect=amounts,
        ),
        patch(
            "app.services.events.cancellation.enqueue_organiser_cancel_refund_job",
            **enqueue,
        ),
    ):
        process_event_cancellation(_Service(client), event_id=EVENT_ID, event_title="Jazz")
    [row] = [
        r for r in _rows(client, "notification_outbox") if r["payload"]["recipient_id"] == BUYER_ID
    ]
    payload: dict[str, Any] = row["payload"]
    assert "payout once" not in payload["refund_detail"]
    return payload


def _assert_review(payload: dict[str, Any]) -> None:
    assert payload["refund_status"] == "review_required"
    # True whether or not money already went: it says neither.
    assert payload["refund_detail"] == (
        "Your refund for this event has been marked for our team to check."
    )


def test_failed_queueing_is_not_reported_as_queued() -> None:
    _assert_review(_buyer_notice(_seeded(), side_effect=RuntimeError("database down")))


def test_nothing_left_to_refund_is_not_reported_as_queued() -> None:
    _assert_review(_buyer_notice(_seeded(), amounts=[0], return_value=True))


def test_card_payment_without_a_proven_number_is_reported_for_review() -> None:
    client = _seeded()
    client.tables["payments"].rows[0]["rail"] = "card"
    with patch(
        "app.services.events.cancellation.load_customer_refund_destination", return_value=None
    ):
        _assert_review(_buyer_notice(client, return_value=True))


def test_one_unqueued_order_puts_the_buyer_under_review() -> None:
    client = _seeded()
    second = "e9000000-0000-0000-0000-0000000000b2"
    item = "e9000000-0000-0000-0000-0000000000c2"
    client.tables["order_item_tickets"].rows.append(
        {"order_item_id": item, "instance_id": INSTANCE_ID}
    )
    client.tables["order_items"].rows.append({"id": item, "order_id": second})
    client.tables["orders"].rows.append(
        {"id": second, "customer_id": BUYER_ID, "checkout_group_id": GROUP_ID}
    )
    _assert_review(_buyer_notice(client, side_effect=[True, RuntimeError("database down")]))


def test_one_order_already_refunded_and_one_unqueued_claims_nothing_about_money() -> None:
    client = _seeded()
    second = "e9000000-0000-0000-0000-0000000000b2"
    item = "e9000000-0000-0000-0000-0000000000c2"
    client.tables["order_item_tickets"].rows.append(
        {"order_item_id": item, "instance_id": INSTANCE_ID}
    )
    client.tables["order_items"].rows.append({"id": item, "order_id": second})
    client.tables["orders"].rows.append(
        {"id": second, "customer_id": BUYER_ID, "checkout_group_id": GROUP_ID}
    )
    # Nothing left on the first order (refunded earlier); the second cannot be queued.
    _assert_review(
        _buyer_notice(client, amounts=[0, 25_000], side_effect=RuntimeError("database down"))
    )


@pytest.mark.parametrize(
    ("job_status", "expected"),
    [
        ("awaiting_payout", "queued"),
        ("needs_destination", "review_required"),
        ("completed", "review_required"),
    ],
)
def test_an_earlier_job_counts_only_while_it_can_still_pay(job_status: str, expected: str) -> None:
    client = _seeded()
    client.table("event_refund_jobs").rows.append(
        {
            "event_id": EVENT_ID,
            "order_id": ORDER_ID,
            "source": "organiser_cancel",
            "source_key": "v1",
            "status": job_status,
        }
    )
    assert _buyer_notice(client, return_value=False)["refund_status"] == expected


def test_schedule_change_enqueues_event_schedule_changed_template() -> None:
    client = _seeded(holder=True)
    _notify_schedule_change(
        client,
        event_id=EVENT_ID,
        event_title="Jazz Night",
        venue="Lusaka Showgrounds",
        holder_user_ids={HOLDER_ID},
    )

    outbox = _rows(client, "notification_outbox")
    assert len(outbox) == 1
    row = outbox[0]
    assert row["template"] == "event_schedule_changed"
    assert row["dedupe_key"] == f"event_schedule_changed:{EVENT_ID}:{HOLDER_ID}:whatsapp"
    assert row["payload"]["recipient_id"] == HOLDER_ID
    assert row["payload"]["event_title"] == "Jazz Night"
    assert row["payload"]["event_date"] == "15 Aug 2026, 20:00 Lusaka time"
    assert row["payload"]["venue"] == "Lusaka Showgrounds"
    assert "todo" not in row["payload"]
