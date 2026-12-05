"""#1249: prepaid SQL guard parity, auto-confirm batch isolation, door double collection."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from app.routers import internal_order_jobs as jobs
from app.services.orders import state
from app.services.payments import door

U = "11111111-1111-1111-1111-111111111111"


def test_sql_prepaid_guard_covers_every_python_prepaid_event() -> None:
    for event in state.PREPAID_PAYMENT_REQUIRED_EVENTS:
        assert f"'{event.value}'" in state._PREPAID_GUARD_EVENTS_SQL
    assert "mark_ready" not in state._PREPAID_GUARD_EVENTS_SQL
    for must in ("ready_for_pickup", "verify_pickup", "mark_delivered", "confirm_received"):
        assert f"'{must}'" in state._PREPAID_GUARD_EVENTS_SQL


def test_auto_confirm_batch_continues_after_a_release_failure() -> None:
    released: list[str] = []

    def release(_client: Any, order_id: str) -> None:
        if order_id == "a":
            raise RuntimeError("ledger down")
        released.append(order_id)

    with (
        patch.object(jobs, "transition_order"),
        patch.object(jobs, "evaluate_and_release", side_effect=release),
    ):
        confirmed, skipped, total = jobs._process_auto_confirm(object(), ["a", "b", "c"])
    assert released == ["b", "c"]
    assert (confirmed, skipped, total) == (3, 0, 3)


def _attempt() -> door.DoorAttempt:
    return door.DoorAttempt(
        id=U,
        dispatch_request_id=U,
        order_id=U,
        amount_ngwee=5_000,
        phone_e164="+260970000000",
        operator="mtn",
        lenco_reference="door-x",
        provider_reference=None,
        status="successful",
        failure_reason=None,
        observed_amount_ngwee=5_000,
        age_seconds=0,
        created_at="now",
    )


def test_double_collection_opens_exception_audits_and_books_suspense_once() -> None:
    booked: list[str] = []
    audits: list[str] = []
    with (
        patch.object(door, "json_rows", return_value=[{"id": U, "new": True}]),
        patch.object(door, "_audit", side_effect=lambda **kw: audits.append(kw["action"])),
        patch.object(door, "_book_exception", side_effect=lambda a, e: booked.append(e)),
    ):
        door._open_double_collection_exception(_attempt(), booked_kind="cod_collected")
    assert audits == ["door_payment.exception.opened"]
    assert booked == [U]


def test_double_collection_replay_does_not_re_audit_but_still_books() -> None:
    booked: list[str] = []
    audits: list[str] = []
    with (
        patch.object(door, "json_rows", return_value=[{"id": U, "new": False}]),
        patch.object(door, "_audit", side_effect=lambda **kw: audits.append(kw["action"])),
        patch.object(door, "_book_exception", side_effect=lambda a, e: booked.append(e)),
    ):
        door._open_double_collection_exception(_attempt(), booked_kind="cod_collected")
    assert audits == []
    assert booked == [U]


def test_book_collection_routes_foreign_kind_to_exception() -> None:
    seen: list[str] = []
    posted = SimpleNamespace(id="t", kind="cod_collected")
    with (
        patch.object(door, "_transaction_id", return_value="x"),
        patch.object(door, "_order_vendor", return_value=U),
        patch.object(door, "post_transaction", return_value=posted),
        patch.object(
            door, "_open_double_collection_exception", side_effect=lambda a, **kw: seen.append("x")
        ),
    ):
        assert door._book_collection(_attempt()) == "t"
    assert seen == ["x"]
