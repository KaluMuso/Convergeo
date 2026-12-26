"""Account deletion clears the person's details from queued notifications."""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.internal_privacy import notification_purge_tick
from app.routers.privacy import anonymize_and_delete_account
from app.services.notifications import erase
from app.services.notifications.erase import erase_outbox_for_account
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient
from tests.test_privacy import USER_A, USER_B, FakeClient, _sample_store

PHONE = "+260971234567"
Rows = dict[str, dict[str, Any]]


def _row(
    row_id: str,
    payload: dict[str, Any],
    *,
    template: str = "order_shipped",
    status: str = "sent",
    key: str | None = None,
) -> dict[str, Any]:
    return {
        "id": row_id,
        "dedupe_key": key or f"{template}:{row_id}:whatsapp",
        "channel": "whatsapp",
        "template": template,
        "status": status,
        "next_retry_at": "2026-12-25T10:00:00+00:00",
        "payload": payload,
    }


def _erase(*rows: dict[str, Any], phone: str | None = PHONE, confirmed: bool = True) -> Rows:
    store: dict[str, list[dict[str, Any]]] = {
        "notification_outbox": list(rows),
        "orders": [{"id": "order-1", "customer_id": USER_A}],
        "jobs": [{"id": "job-1", "customer_id": USER_A}],
        "checkout_groups": [{"id": "cg-1", "customer_id": USER_A}],
    }
    erase_outbox_for_account(
        FakeClient(store), user_id=USER_A, phone=phone, phone_confirmed=confirmed
    )
    return {row["id"]: row for row in store["notification_outbox"]}


@pytest.mark.parametrize(
    "key", ["recipient_id", "owner_user_id", "recipient_user_id", "reporter_user_id", "customer_id"]
)
def test_a_message_to_the_person_loses_everything_but_its_result(key: str) -> None:
    payload = {key: USER_A, "to": PHONE, "email": "a@example.com", "body": "Hi Alice"}
    row = _erase(_row("n1", {**payload, "_suppressed": True, "suppression_reason": "opt_out"}))[
        "n1"
    ]
    assert row["payload"] == {
        "erased": True,
        "_suppressed": True,
        "suppression_reason": "opt_out",
    }
    # The key still stops the same notification from being queued a second time.
    assert (row["status"], row["dedupe_key"]) == ("sent", "order_shipped:n1:whatsapp")


@pytest.mark.parametrize("entity", ["wamid.HBgMMjYw", "job-1:+260971234567", "a@example.com"])
def test_a_key_that_holds_a_number_or_address_is_replaced(entity: str) -> None:
    row = _row("n1", {"recipient_id": USER_A}, key=f"whatsapp_opt_stop:{entity}:whatsapp")
    assert _erase(row)["n1"]["dedupe_key"] == "whatsapp_opt_stop:erased-n1:whatsapp"


@pytest.mark.parametrize("field", ["to", "phone", "phone_e164"])
@pytest.mark.parametrize("number", [PHONE, PHONE[1:]])
def test_a_message_that_holds_only_the_number_is_cleared(field: str, number: str) -> None:
    rows = _erase(_row("n1", {field: number, "body": "Hi"}, template="wa_session_text"))
    assert rows["n1"]["payload"] == {"erased": True}


def test_a_waiting_message_is_cancelled() -> None:
    row = _erase(_row("n1", {"recipient_id": USER_A}, status="pending"))["n1"]
    assert (row["status"], row["next_retry_at"]) == ("failed", None)


def test_an_unconfirmed_number_does_not_cancel_a_waiting_message_to_it() -> None:
    rows = _erase(
        _row("n1", {"to": PHONE}, template="wa_session_text", status="pending"),
        _row("n2", {"to": PHONE}, template="wa_session_text"),
        confirmed=False,
    )
    assert (rows["n1"]["status"], rows["n1"]["payload"]) == ("pending", {"to": PHONE})
    assert rows["n2"]["payload"] == {"erased": True}


@pytest.mark.parametrize(
    ("template", "payload"),
    [
        ("order_shipped", {"recipient_id": USER_B, "to": PHONE}),
        ("order_shipped", {"recipient_id": USER_B, "customer_id": USER_A}),
        ("vendor_new_order", {"vendor_id": "v1", "customer_id": USER_A, "to": PHONE}),
        ("order_shipped", {"recipient_id": USER_B, "to": "+260979999999"}),
        ("order-support-request", {"customer_id": USER_A, "description": "Broken"}),
        ("lane1-return-intent", {"customer_id": USER_A, "description": "Broken"}),
    ],
)
def test_messages_to_others_and_staff_records_are_left_alone(
    template: str, payload: dict[str, Any]
) -> None:
    before = _row("n1", dict(payload), template=template, status="pending")
    assert _erase(before)["n1"] == _row("n1", payload, template=template, status="pending")


@pytest.mark.parametrize(
    ("template", "reference"),
    [
        ("gift_ready_pickup", {"order_id": "order-1"}),
        ("courier_dispatch_request", {"order_id": "order-1"}),
        ("rfq_job_broadcast", {"job_id": "job-1"}),
        ("gift_recipient_notice", {"checkout_group_id": "cg-1"}),
    ],
)
def test_details_the_person_entered_for_others_are_cleared_once_sent(
    template: str, reference: dict[str, str]
) -> None:
    payload = {**reference, "to": "+260979999999", "recipient_name": "Bwalya"}
    other = {**payload, **dict.fromkeys(reference, "another")}
    rows = _erase(
        _row("n1", payload, template=template),
        _row("n2", payload, template=template, status="pending"),
        _row("n3", other, template=template),
        _row("n4", payload, template="vendor_new_order"),
    )
    assert rows["n4"]["payload"] == payload
    assert rows["n1"]["payload"] == {"erased": True}
    assert (rows["n2"]["status"], rows["n2"]["payload"]) == ("pending", payload)
    assert rows["n3"]["payload"] == other


def test_feedback_is_cleared_once_it_is_no_longer_waiting() -> None:
    payload = {"user_id": USER_A, "message": "Call me", "screenshot": "data"}
    rows = _erase(
        _row("n1", payload, template="beta_feedback"),
        _row("n2", payload, template="beta_feedback", status="pending"),
        _row("n3", {**payload, "user_id": USER_B}, template="beta_feedback"),
    )
    assert [row["payload"] for row in rows.values()] == [
        {"erased": True},
        payload,
        rows["n3"]["payload"],
    ]
    assert rows["n3"]["payload"]["message"] == "Call me"


def test_every_page_is_read_and_a_second_run_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(erase, "_BATCH", 2)
    # Rows that stay as they are must not hide the ones after them.
    kept = [_row(f"n{n}", {"customer_id": USER_A, "recipient_id": USER_B}) for n in range(3)]
    mine = [_row(f"n{n}", {"customer_id": USER_A, "to": PHONE}) for n in range(3, 8)]
    once = dict(sorted(_erase(*reversed(mine), *kept).items()))
    assert [row["payload"].get("erased") for row in once.values()] == [None] * 3 + [True] * 5
    before = json.dumps(once)
    assert json.dumps(_erase(*once.values())) == before


def test_every_order_of_the_person_is_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(erase, "_ID_BATCH", 2)
    details = {"gift_name": "Mary"}
    store: dict[str, list[dict[str, Any]]] = {
        "orders": [{"id": f"order-{n}", "customer_id": USER_A} for n in range(5)],
        "notification_outbox": [
            _row(f"n{n}", {"order_id": f"order-{n}", **details}, template="gift_ready_pickup")
            for n in range(5)
        ],
    }
    erase_outbox_for_account(FakeClient(store), user_id=USER_A, phone=None, phone_confirmed=False)
    assert [row["payload"] for row in store["notification_outbox"]] == [{"erased": True}] * 5


def test_a_message_sent_in_the_meantime_keeps_its_result() -> None:
    row = _row("n1", {"recipient_id": USER_A, "to": PHONE}, status="pending")
    store = {"notification_outbox": [row]}
    seen = dict(row)
    row |= {"status": "sent", "payload": {**row["payload"], "_suppressed": True}}
    erase._erase(FakeClient(store), seen, PHONE[1:])
    assert store["notification_outbox"][0]["payload"] == {"erased": True, "_suppressed": True}
    assert store["notification_outbox"][0]["status"] == "sent"


def test_no_phone_number_clears_only_rows_that_name_the_account() -> None:
    rows = _erase(_row("n1", {"recipient_id": USER_A}), _row("n2", {"to": ""}), phone=None)
    assert rows["n1"]["payload"] == {"erased": True}
    assert rows["n2"]["payload"] == {"to": ""}


@pytest.mark.parametrize(
    ("auth_phone", "confirmed_at", "status"),
    [
        (PHONE[1:], "2026-12-01", "failed"),
        ("260979999999", "2026-12-01", "pending"),
        (PHONE[1:], None, "pending"),
    ],
)
def test_deleting_the_account_clears_late_rows_and_trusts_only_a_confirmed_number(
    auth_phone: str, confirmed_at: str | None, status: str
) -> None:
    store = _sample_store(USER_A)
    store["notification_outbox"] = [
        _row("n1", {"recipient_id": USER_A, "to": PHONE}),
        _row("n2", {"to": PHONE}, template="wa_session_text", status="pending"),
    ]

    class LateRowClient(FakeClient):
        def table(self, name: str) -> Any:
            query = super().table(name)
            original = query.update

            def update(payload: dict[str, Any]) -> Any:
                if name == "profiles" and payload.get("deleted_at"):
                    store["notification_outbox"].append(
                        _row("n9", {"recipient_id": USER_A, "to": PHONE}, status="pending")
                    )
                return original(payload)

            query.update = update  # type: ignore[method-assign]
            return query

    client: Any = LateRowClient(store)
    client.auth.admin.get_user_by_id.return_value = SimpleNamespace(
        user=SimpleNamespace(phone=auth_phone, phone_confirmed_at=confirmed_at)
    )
    anonymize_and_delete_account(SupabaseServiceClient(client), user_id=USER_A)

    rows = {row["id"]: row for row in store["notification_outbox"]}
    assert rows["n1"]["payload"] == rows["n9"]["payload"] == {"erased": True}
    assert rows["n9"]["status"] == "failed"
    assert rows["n2"]["status"] == status


def test_a_failed_last_pass_does_not_undo_a_finished_deletion(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = _sample_store(USER_A)
    client: Any = FakeClient(store)
    calls: list[bool] = []

    def flaky(*_: Any, **__: Any) -> None:
        calls.append(client.auth.admin.delete_user.called)
        if len(calls) == 2:
            raise RuntimeError(f"timeout for {PHONE}")

    monkeypatch.setattr("app.routers.privacy.erase_outbox_for_account", flaky)
    anonymize_and_delete_account(SupabaseServiceClient(client), user_id=USER_A)

    # Once before anything is removed, once after everything is.
    assert calls == [False, True]
    assert store["invoices"][0]["snapshot"]["phone"] == "[redacted]"
    assert "Late notifications not cleared" in caplog.text and PHONE not in caplog.text


def test_a_failed_first_pass_stops_before_the_account_is_marked_deleted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _sample_store(USER_A)

    def fail(*_: Any, **__: Any) -> None:
        raise RuntimeError("timeout")

    monkeypatch.setattr("app.routers.privacy.erase_outbox_for_account", fail)
    client: Any = FakeClient(store)
    with pytest.raises(RuntimeError):
        anonymize_and_delete_account(SupabaseServiceClient(client), user_id=USER_A)
    # The person can try again.
    assert not store["profiles"][0].get("deleted_at")


NOW = datetime(2026, 12, 25, 4, 30, tzinfo=UTC)
OLD = "2026-09-20T10:00:00+00:00"
RECENT = "2026-10-01T10:00:00+00:00"


def _clear_old(*rows: dict[str, Any], updated_at: str = OLD) -> tuple[int, Rows]:
    store = {"notification_outbox": [{"updated_at": updated_at, **row} for row in rows]}
    cleared = erase.clear_old_outbox_details(FakeClient(store), now=NOW)
    return cleared, {row["id"]: row for row in store["notification_outbox"]}


def test_an_old_finished_message_keeps_only_its_result() -> None:
    details = {"recipient_id": USER_B, "to": PHONE, "name": "Mary", "delivery_unknown": True}
    cleared, rows = _clear_old(
        _row("a", details, status="failed", key="code_sent:260971234567:whatsapp"),
        _row("b", {"email": "mary@example.com"}, template="gift_recipient_notice"),
    )

    assert cleared == 2
    assert rows["a"]["payload"] == {"erased": True, "delivery_unknown": True}
    assert rows["a"]["dedupe_key"] == "code_sent:erased-a:whatsapp"
    assert (rows["a"]["status"], rows["a"]["template"]) == ("failed", "order_shipped")
    assert rows["b"]["payload"] == {"erased": True}


@pytest.mark.parametrize(
    ("template", "status", "updated_at"),
    [
        ("order_shipped", "sent", RECENT),
        ("order_shipped", "pending", OLD),
        ("order-support-request", "sent", OLD),
        ("lane1-return-intent", "failed", OLD),
        ("admin-support-reply", "sent", OLD),
        ("beta_feedback", "failed", OLD),
    ],
)
def test_recent_waiting_and_staff_messages_are_not_cleared_by_age(
    template: str, status: str, updated_at: str
) -> None:
    row = _row("a", {"to": PHONE}, template=template, status=status)
    cleared, rows = _clear_old(row, updated_at=updated_at)
    assert (cleared, rows["a"]["payload"]) == (0, {"to": PHONE})


def test_an_old_message_without_a_template_is_cleared_too() -> None:
    row = {**_row("a", {"to": PHONE}), "template": None}
    cleared, rows = _clear_old(row)
    assert (cleared, rows["a"]["payload"]) == (1, {"erased": True})


def test_the_daily_call_does_not_block_other_requests() -> None:
    assert not inspect.iscoroutinefunction(notification_purge_tick)


def test_one_run_is_limited_and_the_next_one_goes_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(erase, "_BATCH", 2)
    monkeypatch.setattr(erase, "_OLD_ROWS_PER_RUN", 3)
    store = {
        "notification_outbox": [
            {"updated_at": OLD, **_row(f"row-{number}", {"to": PHONE})} for number in range(6)
        ]
    }
    client = FakeClient(store)
    assert [erase.clear_old_outbox_details(client, now=NOW) for _ in range(3)] == [4, 2, 0]


def test_the_daily_call_needs_the_internal_token() -> None:
    app = create_app()
    row = {"updated_at": "2026-01-01T00:00:00+00:00", **_row("a", {"to": PHONE})}
    store = {"notification_outbox": [row]}
    app.dependency_overrides[get_supabase_client] = lambda: SimpleNamespace(
        client=FakeClient(store)
    )
    url = "/internal/privacy/notification-purge-tick"
    with TestClient(app) as client:
        assert client.post(url).status_code == 401
        assert "to" in store["notification_outbox"][0]["payload"]
        done = client.post(url, headers={"X-Internal-Token": "dev-internal-privacy"})
    assert (done.status_code, done.json()) == (200, {"cleared": 1})
    assert store["notification_outbox"][0]["payload"] == {"erased": True}
