"""One Sentry issue, so one email, per order; a daily limit for bursts."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
import sentry_sdk
from app.services.notifications import staff_alert

DAY = date(2026, 12, 28)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(staff_alert, "_day", None)
    monkeypatch.setattr(staff_alert, "_orders", set())


@pytest.fixture
def events() -> Iterator[list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def keep(event: Any, _hint: Any) -> None:
        sent.append(event)

    before = sentry_sdk.get_global_scope().client
    sentry_sdk.init(dsn="https://key@example.invalid/1", before_send=keep)
    try:
        yield sent
    finally:
        sentry_sdk.get_global_scope().set_client(before)


def _alert(order_id: str, today: date = DAY) -> None:
    staff_alert.alert_staff(
        logging.getLogger("test.staff_alert"), "order %s", order_id=order_id, today=today
    )


def test_each_order_is_its_own_issue(events: list[dict[str, Any]]) -> None:
    for order_id in ("order-a", "order-b", "order-a"):
        _alert(order_id)
    assert [e["fingerprint"][1] for e in events] == ["order-a", "order-b", "order-a"]


def test_a_burst_shares_one_issue_after_the_limit(events: list[dict[str, Any]]) -> None:
    for n in range(50):
        _alert(f"order-{n}")
    issues = {tuple(e["fingerprint"]) for e in events}
    assert len(events) == 50
    assert len(issues) == staff_alert.ORDERS_EMAILED_PER_DAY + 1
    _alert("order-0")
    assert events[-1]["fingerprint"][1] == "order-0"
    _alert("order-99", date(2026, 12, 29))
    assert events[-1]["fingerprint"][1] == "order-99"
    for n in range(100, 110):
        _alert(f"order-{n}", DAY)
    assert events[-1]["fingerprint"][1] == "more-orders"


def test_the_fingerprint_does_not_leak_onto_the_next_error(
    events: list[dict[str, Any]],
) -> None:
    _alert("order-a")
    logging.getLogger("test.staff_alert").error("something else")
    assert "fingerprint" not in events[-1]
