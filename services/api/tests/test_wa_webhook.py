from __future__ import annotations

import copy
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers import webhooks_whatsapp
from app.routers.webhooks_whatsapp import verify_hub_signature
from app.services import whatsapp_consent as consent
from app.services.notifications.dedupe import build_dedupe_key
from app.services.whatsapp.guard import is_stale
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError

VERIFY_TOKEN = "test-verify-token"
APP_SECRET = "test-app-secret"
PROFILE_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
PHONE_E164 = "+260971234567"
PHONE_WA = "260971234567"
WAMID = "wamid.HBgLMjYwOTcxMjM0NTY3FQIAERgSQjJDNDVFNkY3ODkwMTIzNDUAA=="


class _FakeQuery:
    def __init__(self, store: InMemoryStore, table: str) -> None:
        self._store = store
        self._table = table
        self._operation = "select"
        self._filters: list[tuple[str, str, Any]] = []
        self._contains: dict[str, Any] | None = None
        self._limit: int | None = None
        self._payload: dict[str, Any] | None = None
        self._single = False

    def select(self, *_columns: str) -> _FakeQuery:
        self._operation = "select"
        return self

    def update(self, payload: dict[str, Any]) -> _FakeQuery:
        self._operation = "update"
        self._payload = payload
        return self

    def delete(self) -> _FakeQuery:
        self._operation = "delete"
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _FakeQuery:
        self._operation = "insert"
        if isinstance(payload, list):
            self._payload = payload[0]
        else:
            self._payload = payload
        return self

    def eq(self, column: str, value: Any) -> _FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[str]) -> _FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def gte(self, column: str, value: Any) -> _FakeQuery:
        self._filters.append(("gte", column, value))
        return self

    def or_(self, expression: str) -> _FakeQuery:
        self._filters.append(("or", "", expression))
        return self

    def contains(self, column: str, value: dict[str, Any]) -> _FakeQuery:
        self._contains = {column: value}
        return self

    def limit(self, value: int) -> _FakeQuery:
        self._limit = value
        return self

    def maybe_single(self) -> _FakeQuery:
        self._single = True
        return self

    def execute(self) -> MagicMock:
        if self._table == "notification_outbox":
            if self._operation == "insert":
                assert self._payload is not None
                row = self._store.insert_outbox(self._payload)
                return MagicMock(data=[row] if row else None)
            if self._operation == "delete":
                self._store.delete_outbox(self._filters)
                return MagicMock(data=[])
            if self._operation == "update":
                assert self._payload is not None
                updated = self._store.update_outbox(self._filters, self._payload)
                return MagicMock(data=updated)
            rows = self._store.select_outbox(
                filters=self._filters,
                contains=self._contains,
                limit=self._limit,
                single=self._single,
            )
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "whatsapp_inbound_messages":
            return self._store.inbound_execute(self._operation, self._filters, self._payload)

        if self._table == "profiles":
            if self._operation == "update":
                assert self._payload is not None
                updated = self._store.update_profile(self._filters, self._payload)
                return MagicMock(data=updated)
            rows = self._store.select_profiles(self._filters, single=self._single)
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        raise AssertionError(f"Unexpected table: {self._table}")


def _eq_matches(stored: Any, wanted: Any) -> bool:
    """Like PostgREST: a jsonb column is compared with a JSON literal, so it must parse."""
    if isinstance(stored, dict):
        if not isinstance(wanted, str):
            return False  # a Python dict repr would be rejected by the real database
        try:
            return bool(json.loads(wanted) == stored)
        except ValueError:
            return False
    return bool(stored == wanted)


def _or_matches(row: dict[str, Any], expression: str) -> bool:
    """Evaluate the ``col.is.null,col.lt.<iso>`` filter the STOP watermark write uses."""
    for part in expression.split(","):
        column, operator, value = part.split(".", 2)
        stored = row.get(column)
        if operator == "is" and value == "null" and stored is None:
            return True
        if operator == "lt" and stored is not None:
            if datetime.fromisoformat(stored) < datetime.fromisoformat(value):
                return True
    return False


class InMemoryStore:
    def __init__(self) -> None:
        self.outbox: dict[str, dict[str, Any]] = {}
        self.profiles: dict[str, dict[str, Any]] = {}
        self.outbox_updates = 0
        self.profile_updates = 0
        self.outbox_inserts = 0
        self.inbound: dict[str, dict[str, Any]] = {}
        self.inbound_unavailable = False

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)

    def insert_outbox(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        dedupe_key = payload["dedupe_key"]
        if any(row["dedupe_key"] == dedupe_key for row in self.outbox.values()):
            return None
        self.outbox_inserts += 1
        row_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        row = {
            "id": row_id,
            "dedupe_key": dedupe_key,
            "channel": payload["channel"],
            "template": payload.get("template"),
            "payload": copy.deepcopy(payload.get("payload", {})),
            "status": payload.get("status", "pending"),
            "attempts": payload.get("attempts", 0),
            "next_retry_at": payload.get("next_retry_at"),
            "created_at": now,
            "updated_at": now,
        }
        self.outbox[row_id] = row
        return copy.deepcopy(row)

    def inbound_execute(
        self,
        operation: str,
        filters: list[tuple[str, str, Any]],
        payload: dict[str, Any] | None,
    ) -> MagicMock:
        if self.inbound_unavailable:
            raise RuntimeError("inbound table unavailable")

        def matches(row: dict[str, Any]) -> bool:
            for op, col, val in filters:
                if op == "eq" and row.get(col) != val:
                    return False
                if op == "gte" and not str(row.get(col)) >= str(val):
                    return False
            return True

        if operation == "insert":
            assert payload is not None
            key = payload["wa_message_id"]
            if key in self.inbound:
                raise APIError({"code": "23505", "message": "duplicate", "details": "", "hint": ""})
            self.inbound[key] = copy.deepcopy(payload)
            return MagicMock(data=[copy.deepcopy(payload)])
        if operation == "delete":
            for key in [k for k, row in self.inbound.items() if matches(row)]:
                del self.inbound[key]
            return MagicMock(data=[])
        rows = [copy.deepcopy(r) for r in self.inbound.values() if matches(r)]
        return MagicMock(data=rows)

    def delete_outbox(self, filters: list[tuple[str, str, Any]]) -> None:
        for row_id, row in list(self.outbox.items()):
            if all(row.get(column) == value for _op, column, value in filters):
                del self.outbox[row_id]

    def seed_outbox(
        self,
        *,
        whatsapp_message_id: str,
        status: str = "sent",
        delivery_status: str | None = None,
        recipient_id: str = PROFILE_ID,
        event_type: str = "order_confirmed",
        entity_id: str = "ord-test-1",
        template: str = "order_confirmed",
        recipient_key: str = "recipient_id",
    ) -> dict[str, Any]:
        row_id = str(uuid.uuid4())
        payload: dict[str, Any] = {
            "whatsapp_message_id": whatsapp_message_id,
            recipient_key: recipient_id,
        }
        if delivery_status is not None:
            payload["delivery_status"] = delivery_status
        now = datetime.now(UTC).isoformat()
        row = {
            "id": row_id,
            "dedupe_key": build_dedupe_key(event_type, entity_id, "whatsapp"),
            "channel": "whatsapp",
            "template": template,
            "payload": payload,
            "status": status,
            "attempts": 0,
            "next_retry_at": None,
            "created_at": now,
            "updated_at": now,
        }
        self.outbox[row_id] = row
        return copy.deepcopy(row)

    def seed_profile(
        self,
        *,
        profile_id: str = PROFILE_ID,
        phone: str = PHONE_E164,
        locale: str = "en",
        notif_prefs: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        row = {
            "id": profile_id,
            "phone": phone,
            "locale": locale,
            "notif_prefs": notif_prefs or {"whatsapp": True, "sms": True, "email": True},
        }
        self.profiles[profile_id] = row
        return copy.deepcopy(row)

    def select_outbox(
        self,
        *,
        filters: list[tuple[str, str, Any]],
        contains: dict[str, Any] | None,
        limit: int | None,
        single: bool,
    ) -> list[dict[str, Any]]:
        rows = [copy.deepcopy(row) for row in self.outbox.values()]
        for op, column, value in filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
        if contains is not None:
            for column, expected in contains.items():
                if column == "payload":
                    rows = [
                        row
                        for row in rows
                        if isinstance(row.get("payload"), dict)
                        and all(row["payload"].get(key) == val for key, val in expected.items())
                    ]
        if limit is not None:
            rows = rows[:limit]
        if single:
            return rows[:1]
        return rows

    def update_outbox(
        self,
        filters: list[tuple[str, str, Any]],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        self.outbox_updates += 1
        updated: list[dict[str, Any]] = []
        for row in self.outbox.values():
            if all(row.get(col) == val for op, col, val in filters if op == "eq"):
                row.update(copy.deepcopy(payload))
                if "payload" in payload and isinstance(payload["payload"], dict):
                    merged = dict(row.get("payload", {}))
                    merged.update(payload["payload"])
                    row["payload"] = merged
                updated.append(copy.deepcopy(row))
        return updated

    def select_profiles(
        self,
        filters: list[tuple[str, str, Any]],
        *,
        single: bool,
    ) -> list[dict[str, Any]]:
        rows = [copy.deepcopy(row) for row in self.profiles.values()]
        for op, column, value in filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
            elif op == "in":
                rows = [row for row in rows if row.get(column) in value]
        if single:
            return rows[:1]
        return rows

    def update_profile(
        self,
        filters: list[tuple[str, str, Any]],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        self.profile_updates += 1
        updated: list[dict[str, Any]] = []
        for row in self.profiles.values():
            if all(
                _eq_matches(row.get(col), val) for op, col, val in filters if op == "eq"
            ) and all(_or_matches(row, expr) for op, _col, expr in filters if op == "or"):
                row.update(copy.deepcopy(payload))
                updated.append(copy.deepcopy(row))
        return updated


def _sign_body(body: bytes, secret: str = APP_SECRET) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _status_payload(*, message_id: str = WAMID, status: str = "delivered") -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "123"},
                            "statuses": [
                                {
                                    "id": message_id,
                                    "status": status,
                                    "timestamp": "1710000000",
                                    "recipient_id": PHONE_WA,
                                }
                            ],
                        },
                        "field": "messages",
                    }
                ],
            }
        ],
    }


def _inbound_payload(
    *,
    body: str,
    sender: str = PHONE_WA,
    message_id: str = "wamid.inbound",
    timestamp: int | None = None,
) -> dict[str, Any]:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "123"},
                            "contacts": [{"profile": {"name": "Test"}, "wa_id": sender}],
                            "messages": [
                                {
                                    "from": sender,
                                    "id": message_id,
                                    "timestamp": ts,
                                    "text": {"body": body},
                                    "type": "text",
                                }
                            ],
                        },
                        "field": "messages",
                    }
                ],
            }
        ],
    }


@pytest.fixture
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def webhook_client(
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("WHATSAPP_APP_SECRET", APP_SECRET)

    service_wrapper = MagicMock(spec=SupabaseServiceClient)
    service_wrapper.client = store

    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client

    app.dependency_overrides.clear()


def test_verify_token_handshake(webhook_client: TestClient) -> None:
    response = webhook_client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": VERIFY_TOKEN,
            "hub.challenge": "1234567890",
        },
    )
    assert response.status_code == 200
    assert response.text == "1234567890"


def test_verify_token_rejects_bad_token(webhook_client: TestClient) -> None:
    response = webhook_client.get(
        "/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "1234567890",
        },
    )
    assert response.status_code == 403


def test_forged_post_rejected_nothing_applied(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID)
    store.seed_profile()
    body = json.dumps(_status_payload()).encode("utf-8")

    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )

    assert response.status_code == 403
    assert store.outbox_updates == 0
    assert store.profile_updates == 0
    row = next(iter(store.outbox.values()))
    assert row["status"] == "sent"
    assert store.profiles[PROFILE_ID]["notif_prefs"] == {
        "whatsapp": True,
        "sms": True,
        "email": True,
    }


def test_stop_switches_off_whatsapp_only(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile()
    body = json.dumps(_inbound_payload(body="STOP")).encode("utf-8")

    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_body(body),
        },
    )

    assert response.status_code == 200
    prefs = store.profiles[PROFILE_ID]["notif_prefs"]
    assert prefs == {"whatsapp": False, "sms": True, "email": True}
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None


SAVED: dict[str, Any] = {
    "whatsapp": True,
    "sms": True,
    "email": True,
    "marketing_email": True,
    "marketing_email_opt_in_at": "2026-12-01T08:00:00+00:00",
    "marketing_email_opt_in_source": "account_preferences",
}


@pytest.mark.parametrize("email_on", [True, False])
def test_stop_and_start_change_only_whatsapp_however_often(
    webhook_client: TestClient,
    store: InMemoryStore,
    email_on: bool,
) -> None:
    saved = {**SAVED, "email": email_on, "marketing_email": email_on}
    store.seed_profile(notif_prefs=dict(saved))
    now = int(time.time())
    steps = [("Stop!", 60, False), ("STOP", 50, False), ("START", 40, True), ("START", 30, True)]
    for number, (word, ago, whatsapp) in enumerate(steps):
        message_id = f"wamid.keep-{number}"
        for _ in range(2):  # Meta can deliver the same message twice
            status = _post_opt(
                webhook_client, body=word, message_id=message_id, timestamp=now - ago
            )
            assert status == 200
            assert store.profiles[PROFILE_ID]["notif_prefs"] == {**saved, "whatsapp": whatsapp}


def test_stop_does_not_undo_an_email_choice_made_at_the_same_moment(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.seed_profile(notif_prefs=dict(SAVED))
    real = webhooks_whatsapp._write_stop

    def switch_email_off_first(*args: Any, **kwargs: Any) -> bool:
        store.profiles[PROFILE_ID]["notif_prefs"] = {**SAVED, "email": False}
        return real(*args, **kwargs)

    monkeypatch.setattr(webhooks_whatsapp, "_write_stop", switch_email_off_first)
    assert _post_opt(webhook_client, body="STOP") == 200
    expected = {**SAVED, "email": False, "whatsapp": False}
    assert store.profiles[PROFILE_ID]["notif_prefs"] == expected


def _database_down_after_an_email_choice(
    store: InMemoryStore, monkeypatch: pytest.MonkeyPatch, *, failures: int
) -> None:
    """The person switches email off, then the next ``failures`` settings writes fail."""
    real_update = store.update_profile
    calls = {"n": 0}

    def failing(filters: list[tuple[str, str, Any]], payload: dict[str, Any]) -> Any:
        if "notif_prefs" not in payload:
            return real_update(filters, payload)
        calls["n"] += 1
        if calls["n"] == 1:
            store.profiles[PROFILE_ID]["notif_prefs"] = {**SAVED, "email": False}
        if calls["n"] <= failures:
            raise RuntimeError("database down")
        return real_update(filters, payload)

    monkeypatch.setattr(store, "update_profile", failing)


def test_stop_after_a_failed_save_keeps_the_newest_email_choice(
    webhook_client: TestClient, store: InMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.seed_profile(notif_prefs=dict(SAVED))
    _database_down_after_an_email_choice(store, monkeypatch, failures=1)
    assert _post_opt(webhook_client, body="STOP") == 200
    expected = {**SAVED, "email": False, "whatsapp": False}
    assert store.profiles[PROFILE_ID]["notif_prefs"] == expected


def test_a_stop_that_cannot_be_saved_leaves_email_alone_and_finishes_on_redelivery(
    webhook_client: TestClient, store: InMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.seed_profile(notif_prefs=dict(SAVED))
    store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] = "2026-12-01T08:00:00+00:00"
    _database_down_after_an_email_choice(store, monkeypatch, failures=4)
    now = int(time.time())
    post = {"body": "STOP", "message_id": "wamid.stop-db-down", "timestamp": now}

    assert _post_opt(webhook_client, **post) == 500  # Meta delivers it again
    row = store.profiles[PROFILE_ID]
    assert row["notif_prefs"] == {**SAVED, "email": False}  # untouched, not an older copy
    assert row["whatsapp_opt_in_at"] is None
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]

    assert _post_opt(webhook_client, **post) == 200
    assert row["notif_prefs"] == {**SAVED, "email": False, "whatsapp": False}


def test_a_start_that_cannot_be_undone_never_writes_older_settings_back() -> None:
    client = MagicMock()
    opt_in = "2026-12-27T09:00:00+00:00"
    table = client.table.return_value
    read = table.select.return_value.eq.return_value.maybe_single.return_value.execute
    read.return_value.data = {"notif_prefs": dict(SAVED), "whatsapp_opt_in_at": opt_in}
    write = table.update.return_value.eq.return_value.eq.return_value
    write.eq.return_value.execute.return_value.data = []  # someone else keeps changing the row

    webhooks_whatsapp._revert_start(client, PROFILE_ID, opt_in_at_iso=opt_in)

    assert table.update.call_args_list[-1].args == ({"whatsapp_opt_in_at": None},)


def test_start_changes_nothing_but_whatsapp(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={**SAVED, "whatsapp": False})
    now = int(time.time())
    assert _post_opt(webhook_client, body="START", message_id="wamid.keep-3", timestamp=now) == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"] == SAVED


def test_cancel_alone_does_not_opt_out(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs=dict(SAVED))
    now = int(time.time())
    assert _post_opt(webhook_client, body="cancel", message_id="wamid.keep-4", timestamp=now) == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"] == SAVED


def test_a_number_on_two_accounts_stops_both_and_starts_none(
    webhook_client: TestClient, store: InMemoryStore
) -> None:
    store.seed_profile()
    store.seed_profile(profile_id="second-account")

    assert _post_opt(webhook_client, body="STOP") == 200
    prefs = [row["notif_prefs"] for row in store.profiles.values()]
    assert prefs == [{"whatsapp": False, "sms": True, "email": True}] * 2
    assert len(store.outbox) == 1

    assert _post_opt(webhook_client, body="START", message_id="wamid.start-both") == 200
    assert [row["notif_prefs"]["whatsapp"] for row in store.profiles.values()] == [False, False]


def test_a_tap_on_a_stop_button_opts_out(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs=dict(SAVED))
    payload = _inbound_payload(body="", message_id="wamid.keep-5")
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    del message["text"]
    message.update(type="button", button={"text": "Stop promotions", "payload": "x"})
    body = json.dumps(payload).encode("utf-8")
    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)},
    )
    assert response.status_code == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


def test_a_stale_stop_still_opts_out(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    """The vendor lanes ignore old messages; STOP is handled before them."""
    store.seed_profile()
    payload = _inbound_payload(body="STOP", message_id="wamid.old-stop")
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["timestamp"] = "1000000000"
    assert is_stale(message)
    body = json.dumps(payload).encode("utf-8")

    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)},
    )

    assert response.status_code == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


@pytest.mark.parametrize("locale", ["en", "bem"])
def test_stop_inbound_enqueues_stop_confirmation(
    webhook_client: TestClient,
    store: InMemoryStore,
    locale: str,
) -> None:
    store.seed_profile(locale=locale)
    inbound_id = "wamid.stop-ack-1"
    body = json.dumps(_inbound_payload(body="STOP", message_id=inbound_id)).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    response = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert response.status_code == 200
    ack_rows = [
        row for row in store.outbox.values() if row.get("template") == "compliance_confirmation"
    ]
    assert len(ack_rows) == 1
    ack = ack_rows[0]
    assert ack["dedupe_key"] == build_dedupe_key("whatsapp_opt_stop", inbound_id, "whatsapp")
    assert "not get any more WhatsApp messages" in ack["payload"]["confirmation_body"]
    # English text goes in the English template, whatever language the person uses.
    assert ack["payload"]["locale"] == "en"
    assert ack["payload"]["recipient_id"] == PROFILE_ID


def test_start_inbound_enqueues_start_confirmation(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    inbound_id = "wamid.start-ack-1"
    body = json.dumps(_inbound_payload(body="start", message_id=inbound_id)).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    response = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert response.status_code == 200
    ack_rows = [
        row for row in store.outbox.values() if row.get("template") == "compliance_confirmation"
    ]
    assert len(ack_rows) == 1
    ack = ack_rows[0]
    assert ack["dedupe_key"] == build_dedupe_key("whatsapp_opt_start", inbound_id, "whatsapp")
    assert "are on again" in ack["payload"]["confirmation_body"]


def test_duplicate_stop_inbound_does_not_double_enqueue_confirmation(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile()
    inbound_id = "wamid.stop-dup"
    body = json.dumps(_inbound_payload(body="STOP", message_id=inbound_id)).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    first = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)
    second = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    ack_rows = [
        row for row in store.outbox.values() if row.get("template") == "compliance_confirmation"
    ]
    assert len(ack_rows) == 1
    assert store.outbox_inserts == 1


def _post_opt(webhook_client: TestClient, **kwargs: Any) -> int:
    body = json.dumps(_inbound_payload(**kwargs)).encode("utf-8")
    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)},
    )
    return int(response.status_code)


def test_start_reenables_whatsapp_only(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(
        notif_prefs={"whatsapp": False, "sms": False, "email": False},
    )

    assert _post_opt(webhook_client, body="start", message_id="wamid.start-1") == 200

    prefs = store.profiles[PROFILE_ID]["notif_prefs"]
    # START must never switch on SMS or email.
    assert prefs == {"whatsapp": True, "sms": False, "email": False}
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is not None


def test_start_keeps_existing_sms_and_email_choices(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": True, "email": False})

    assert _post_opt(webhook_client, body="START", message_id="wamid.start-2") == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"] == {
        "whatsapp": True,
        "sms": True,
        "email": False,
    }


def test_replayed_start_after_stop_does_not_resubscribe(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})

    assert _post_opt(webhook_client, body="START", message_id="wamid.start-3") == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True
    assert _post_opt(webhook_client, body="STOP", message_id="wamid.stop-3") == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None

    # Meta redelivers the old START (same message id): it must stay opted out.
    assert _post_opt(webhook_client, body="START", message_id="wamid.start-3") == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None


def test_start_write_failure_releases_claim_so_retry_can_finish(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    real_update = store.update_profile
    calls = {"n": 0}

    def flaky(filters: list[tuple[str, str, Any]], payload: dict[str, Any]) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("db down")
        return real_update(filters, payload)

    monkeypatch.setattr(store, "update_profile", flaky)

    # 5xx makes Meta redeliver the message.
    assert _post_opt(webhook_client, body="START", message_id="wamid.start-6") == 500
    # Claim released: no confirmation promising a subscription that never happened.
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False

    # Meta retries the same message id: it now completes.
    assert _post_opt(webhook_client, body="START", message_id="wamid.start-6") == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True


def test_older_start_after_newer_stop_does_not_resubscribe(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())

    # STOP typed at now-30s is processed first; a START typed earlier (now-60s, different
    # message id) arrives late. STOP wins even though the START is "new" to us.
    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-1", timestamp=now - 30) == 200
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.a-1", timestamp=now - 60) == 200
    )

    prefs = store.profiles[PROFILE_ID]["notif_prefs"]
    assert prefs["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None
    assert not [
        r for r in store.outbox.values() if r["dedupe_key"].startswith("whatsapp_opt_start")
    ]


def test_start_at_same_second_as_stop_loses(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    stamp = int(time.time()) - 20

    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-2", timestamp=stamp) == 200
    assert _post_opt(webhook_client, body="START", message_id="wamid.a-2", timestamp=stamp) == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


def test_start_newer_than_stop_resubscribes(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())

    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-3", timestamp=now - 60) == 200
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.a-3", timestamp=now - 10) == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is not None


def test_consent_ledger_down_ignores_start_and_stop_applies_but_asks_for_redelivery(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    store.inbound_unavailable = True

    assert _post_opt(webhook_client, body="START", message_id="wamid.a-4") == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False

    store.profiles[PROFILE_ID]["notif_prefs"] = {"whatsapp": True, "sms": True, "email": True}
    # The opt-out is applied at once, but the ledger write failed: 5xx so Meta redelivers.
    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-4") == 500
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


def test_stop_ledger_failure_then_recovery_still_blocks_older_start(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())
    store.inbound_unavailable = True
    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-9", timestamp=now - 30) == 500

    # Ledger recovers; Meta redelivers the STOP (now recorded), then an older START arrives.
    store.inbound_unavailable = False
    assert _post_opt(webhook_client, body="STOP", message_id="wamid.s-9", timestamp=now - 30) == 200
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.a-9", timestamp=now - 60) == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None


def test_failed_stop_ledger_insert_then_recovery_older_start_first_stays_off(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())
    stop_time = datetime.fromtimestamp(now - 30, tz=UTC)

    # The STOP's ledger insert fails: opt-out is applied, 5xx asks Meta to redeliver.
    store.inbound_unavailable = True
    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.s-m1", timestamp=now - 30) == 500
    )
    profile = store.profiles[PROFILE_ID]
    assert profile["notif_prefs"]["whatsapp"] is False
    # The STOP time was stored with the opt-out in the same profile write.
    assert datetime.fromisoformat(profile["whatsapp_stop_at"]) == stop_time

    # Ledger recovers, but an OLDER START arrives before the STOP is redelivered.
    store.inbound_unavailable = False
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.a-m1", timestamp=now - 60) == 200
    )
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]

    # The STOP is redelivered and recorded; still off. A genuinely newer START then works.
    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.s-m1", timestamp=now - 30) == 200
    )
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.a-m2", timestamp=now - 5) == 200
    )
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True


def test_older_stop_never_moves_the_stored_stop_time_backwards(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())

    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.s-m2", timestamp=now - 10) == 200
    )
    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.s-m3", timestamp=now - 50) == 200
    )

    stored = datetime.fromisoformat(store.profiles[PROFILE_ID]["whatsapp_stop_at"])
    assert stored == datetime.fromtimestamp(now - 10, tz=UTC)


def test_racing_stops_with_a_stale_marker_read_never_move_the_watermark_back(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The older STOP read the marker before the newer one wrote it: the DB still refuses."""
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})
    now = int(time.time())
    # Every marker read sees "no STOP yet", as the older handler did mid-race.
    monkeypatch.setattr(
        "app.services.whatsapp_consent.read_stop_marker", lambda *_a, **_k: (True, None)
    )

    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.r-new", timestamp=now - 10) == 200
    )
    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.r-old", timestamp=now - 50) == 200
    )

    stored = datetime.fromisoformat(store.profiles[PROFILE_ID]["whatsapp_stop_at"])
    assert stored == datetime.fromtimestamp(now - 10, tz=UTC)
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


def test_replayed_stop_superseded_by_a_newer_start_sends_no_unsubscribe_confirmation(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    # The STOP's profile write landed (marker = its time) but its ledger insert failed, so Meta
    # redelivers it later; meanwhile a newer START legitimately re-subscribed the person.
    stop_time = datetime.fromtimestamp(now - 60, tz=UTC)
    store.profiles[PROFILE_ID]["whatsapp_stop_at"] = stop_time.isoformat()
    assert _post_opt(webhook_client, body="START", message_id="wamid.sup-s", timestamp=now) == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True
    store.outbox.clear()

    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.sup-x", timestamp=now - 60) == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_start_write_is_refused_by_the_database_when_a_stop_marker_landed_first(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both pre-checks pass (stale reads); the conditional UPDATE still refuses the START."""
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    store.profiles[PROFILE_ID]["whatsapp_stop_at"] = datetime.fromtimestamp(
        now + 5, tz=UTC
    ).isoformat()
    monkeypatch.setattr("app.services.whatsapp_consent.stop_at_or_after", lambda *_a, **_k: False)
    monkeypatch.setattr(
        "app.services.whatsapp_consent.profile_stop_at_or_after", lambda *_a, **_k: False
    )

    assert _post_opt(webhook_client, body="START", message_id="wamid.cond-1", timestamp=now) == 200

    profile = store.profiles[PROFILE_ID]
    assert profile["notif_prefs"]["whatsapp"] is False
    assert profile.get("whatsapp_opt_in_at") is None
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_start_never_writes_back_stale_sms_and_email_settings_from_an_earlier_read(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An earlier-timestamped STOP lands after START read the profile: SMS/email stay off."""
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": True, "email": True})

    fired: list[bool] = []

    def stop_lands_meanwhile(*_a: Any, **_k: Any) -> bool:
        if fired:
            return False
        fired.append(True)
        store.profiles[PROFILE_ID]["notif_prefs"] = {
            "whatsapp": False,
            "sms": False,
            "email": False,
        }
        store.profiles[PROFILE_ID]["whatsapp_stop_at"] = datetime.fromtimestamp(
            now - 60, tz=UTC
        ).isoformat()
        return False

    monkeypatch.setattr("app.services.whatsapp_consent.stop_at_or_after", lambda *_a, **_k: False)
    monkeypatch.setattr(
        "app.services.whatsapp_consent.profile_stop_at_or_after", stop_lands_meanwhile
    )
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.cas-1", timestamp=now - 30) == 200
    )

    prefs = store.profiles[PROFILE_ID]["notif_prefs"]
    assert prefs["whatsapp"] is True
    assert prefs["sms"] is False
    assert prefs["email"] is False


def test_start_from_a_replaced_number_cannot_consent_the_new_number(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The profile phone changes after START resolved it: the write refuses, WhatsApp stays off."""
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    real_stop_check = consent.profile_stop_at_or_after

    def number_replaced_meanwhile(*args: Any, **kwargs: Any) -> bool:
        store.profiles[PROFILE_ID]["phone"] = "+260971000999"
        return real_stop_check(*args, **kwargs)

    monkeypatch.setattr(
        "app.services.whatsapp_consent.profile_stop_at_or_after", number_replaced_meanwhile
    )
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.phone-1", timestamp=now - 30)
        == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_unverified_start_rollback_keeps_sms_and_email_settings(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed ledger read after the START write reverts WhatsApp only, not SMS or email."""
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": True, "email": True})
    calls = {"n": 0}

    def lookup(*_a: Any, **_k: Any) -> bool:
        calls["n"] += 1
        return calls["n"] > 1  # fine before the write, "cannot tell" (fail closed) after it

    monkeypatch.setattr("app.services.whatsapp_consent.stop_at_or_after", lookup)
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.roll-1", timestamp=now - 30)
        == 200
    )

    prefs = store.profiles[PROFILE_ID]["notif_prefs"]
    assert prefs == {"whatsapp": False, "sms": True, "email": True}
    assert store.profiles[PROFILE_ID].get("whatsapp_opt_in_at") is None
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_rollback_never_undoes_a_newer_start_that_resubscribed(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An older START's rollback must not switch off a subscription a newer START just made."""
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": True, "email": True})
    calls = {"n": 0}

    def lookup(*_a: Any, **_k: Any) -> bool:
        calls["n"] += 1
        if calls["n"] == 2:
            # After our START write, a newer START re-subscribes (its own opt-in time).
            store.profiles[PROFILE_ID]["notif_prefs"] = {
                "whatsapp": True,
                "sms": True,
                "email": True,
            }
            store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] = datetime.fromtimestamp(
                now + 600, tz=UTC
            ).isoformat()
        return calls["n"] > 1

    monkeypatch.setattr("app.services.whatsapp_consent.stop_at_or_after", lookup)
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.roll-2", timestamp=now - 30)
        == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is not None


def test_crash_right_after_start_write_then_stop_still_wins(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = int(time.time())
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})

    def boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("process died right after the START write")

    with monkeypatch.context() as patch:
        patch.setattr("app.routers.webhooks_whatsapp._enqueue_opt_confirmation", boom)
        try:
            _post_opt(webhook_client, body="START", message_id="wamid.crash-s", timestamp=now - 30)
        except RuntimeError:
            pass
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is True

    assert (
        _post_opt(webhook_client, body="STOP", message_id="wamid.crash-x", timestamp=now - 10)
        == 200
    )

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    # Meta redelivers the older START: it must not switch WhatsApp back on.
    assert (
        _post_opt(webhook_client, body="START", message_id="wamid.crash-s2", timestamp=now - 30)
        == 200
    )
    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False


def test_stop_landing_between_start_check_and_write_still_wins(
    webhook_client: TestClient,
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    real_update = store.update_profile
    calls = {"n": 0}

    def racing(filters: list[tuple[str, str, Any]], payload: dict[str, Any]) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            # A STOP recorded (newer than the START) just before this START write lands.
            store.inbound["wamid.s-race"] = {
                "wa_message_id": "wamid.s-race",
                "profile_id": PROFILE_ID,
                "message_type": "consent_stop",
                "received_at": datetime.fromtimestamp(time.time() + 1, tz=UTC).isoformat(),
            }
        return real_update(filters, payload)

    monkeypatch.setattr(store, "update_profile", racing)

    assert _post_opt(webhook_client, body="START", message_id="wamid.a-race") == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID]["whatsapp_opt_in_at"] is None
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_stale_start_is_ignored(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": False, "email": False})
    old = int(time.time()) - 3600

    assert _post_opt(webhook_client, body="START", message_id="wamid.start-4", timestamp=old) == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"]["whatsapp"] is False
    assert store.profiles[PROFILE_ID].get("whatsapp_opt_in_at") is None
    # No "you are subscribed" confirmation for a START that was not applied.
    assert not [r for r in store.outbox.values() if r.get("template") == "compliance_confirmation"]


def test_stop_still_applies_when_replayed(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    """A redelivery after an attempt that reached the ledger but not the profile."""
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": True, "email": True})
    sent_at = int(time.time())
    store.inbound["wamid.stop-5"] = {"wa_message_id": "wamid.stop-5"}

    status = _post_opt(webhook_client, body="STOP", message_id="wamid.stop-5", timestamp=sent_at)

    assert status == 200
    assert store.profiles[PROFILE_ID]["notif_prefs"] == {
        "whatsapp": False,
        "sms": True,
        "email": True,
    }


def test_a_new_stop_after_switching_back_on_still_applies(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    """A second STOP with its own id and a later time is a new choice, not a replay."""
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": True, "email": True})
    sent_at = int(time.time()) - 60

    stop = {"body": "STOP", "message_id": "wamid.stop-7", "timestamp": sent_at}
    assert _post_opt(webhook_client, **stop) == 200
    store.profiles[PROFILE_ID]["notif_prefs"] = {"whatsapp": True, "sms": True, "email": True}
    again = {"body": "STOP", "message_id": "wamid.stop-8", "timestamp": sent_at + 1}
    assert _post_opt(webhook_client, **again) == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"] == {
        "whatsapp": False,
        "sms": True,
        "email": True,
    }


def test_replayed_stop_does_not_undo_a_later_choice_to_switch_back_on(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    """Meta redelivers the same message with the same time, so it is not a new STOP."""
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": True, "email": True})
    # One send time for both deliveries: reading the clock twice made this depend on
    # whether a second ticked over between them.
    sent_at = int(time.time())
    stop = {"body": "STOP", "message_id": "wamid.stop-6", "timestamp": sent_at}

    assert _post_opt(webhook_client, **stop) == 200
    store.profiles[PROFILE_ID]["notif_prefs"] = {"whatsapp": True, "sms": True, "email": True}
    assert _post_opt(webhook_client, **stop) == 200

    assert store.profiles[PROFILE_ID]["notif_prefs"] == {
        "whatsapp": True,
        "sms": True,
        "email": True,
    }


def test_duplicate_status_events_are_idempotent(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent", delivery_status="delivered")
    body = json.dumps(_status_payload(status="delivered")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    first = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)
    second = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert store.outbox_updates == 0
    row = next(iter(store.outbox.values()))
    assert row["status"] == "sent"
    assert row["payload"]["delivery_status"] == "delivered"


def test_status_callback_updates_outbox(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent")
    store.seed_profile()
    body = json.dumps(_status_payload(status="failed")).encode("utf-8")

    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_body(body),
        },
    )

    assert response.status_code == 200
    assert store.outbox_updates == 1
    row = next(row for row in store.outbox.values() if row["channel"] == "whatsapp")
    assert row["status"] == "failed"
    assert row["payload"]["delivery_status"] == "failed"


def test_failed_status_webhook_enqueues_email_fallback(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent")
    store.seed_profile()
    body = json.dumps(_status_payload(status="failed")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    response = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert response.status_code == 200
    email_rows = [row for row in store.outbox.values() if row["channel"] == "email"]
    assert len(email_rows) == 1
    email = email_rows[0]
    assert email["dedupe_key"] == build_dedupe_key("order_confirmed", "ord-test-1", "email")
    assert email["status"] == "pending"
    assert email["payload"]["recipient_id"] == PROFILE_ID
    assert email["payload"]["fallback"]["to_channel"] == "email"


def test_duplicate_failed_status_webhook_does_not_double_enqueue_fallback(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent")
    store.seed_profile()
    body = json.dumps(_status_payload(status="failed")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    first = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)
    second = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    email_rows = [row for row in store.outbox.values() if row["channel"] == "email"]
    assert len(email_rows) == 1
    assert store.outbox_inserts == 1


def test_undelivered_status_webhook_enqueues_email_fallback(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent")
    store.seed_profile()
    body = json.dumps(_status_payload(status="undelivered")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(body),
    }

    response = webhook_client.post("/webhooks/whatsapp", content=body, headers=headers)

    assert response.status_code == 200
    whatsapp_row = next(row for row in store.outbox.values() if row["channel"] == "whatsapp")
    assert whatsapp_row["status"] == "failed"
    assert whatsapp_row["payload"]["delivery_status"] == "undelivered"
    email_rows = [row for row in store.outbox.values() if row["channel"] == "email"]
    assert len(email_rows) == 1


def test_delivered_status_webhook_enqueues_no_fallback(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(whatsapp_message_id=WAMID, status="sent")
    store.seed_profile()
    body = json.dumps(_status_payload(status="delivered")).encode("utf-8")

    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_body(body),
        },
    )

    assert response.status_code == 200
    sms_rows = [row for row in store.outbox.values() if row["channel"] == "sms"]
    assert sms_rows == []
    assert store.outbox_inserts == 0


def test_unknown_sender_logged_and_200(
    webhook_client: TestClient,
    store: InMemoryStore,
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = json.dumps(_inbound_payload(body="Hello support", sender="260999999999")).encode("utf-8")

    with caplog.at_level("INFO"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    assert store.profile_updates == 0
    assert any(
        "whatsapp support inbound" in record.message
        and record.__dict__.get("event") == "unknown_inbound"
        for record in caplog.records
    ) or any("unknown_inbound" in str(record.__dict__) for record in caplog.records)


def test_unmatched_status_logs_meta_error_code_without_phone(
    webhook_client: TestClient,
    store: InMemoryStore,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # No outbox row for this wamid (e.g. an OTP sent by the auth hook). The log must say why
    # Meta failed it, but never carry the recipient number or the free-text error body.
    # WAMID base64-decodes to the recipient number, so the full id must not be logged either.
    payload = _status_payload(message_id=WAMID, status="failed")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status["errors"] = [
        {
            "code": 131026,
            "title": "Message undeliverable",
            "message": f"Message undeliverable to {PHONE_WA}",
            "error_data": {"details": f"recipient {PHONE_WA} is not on WhatsApp"},
        }
    ]
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    assert store.outbox_updates == 0
    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    assert len(records) == 1
    extra = records[0].__dict__
    assert extra["status"] == "failed"
    assert extra["meta_errors"] == [{"code": 131026, "title": "Message undeliverable"}]
    assert extra["whatsapp_message_id_tail"] == WAMID[-6:]
    rendered = f"{extra} {records[0].getMessage()}"
    assert PHONE_WA not in rendered
    assert WAMID not in rendered
    assert WAMID[:-6] not in rendered
    assert "whatsapp_message_id" not in extra


def test_unmatched_status_without_errors_logs_empty_list(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = json.dumps(_status_payload(message_id="wamid.NONE", status="delivered")).encode("utf-8")

    with caplog.at_level("WARNING"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    assert records[0].__dict__["meta_errors"] == []


def test_unknown_inbound_log_masks_phone_and_message_id(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = _inbound_payload(body="Hello support", sender="260999999999")
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    message["id"] = WAMID
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("INFO"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    records = [
        r
        for r in caplog.records
        if r.__dict__.get("event") in {"unknown_inbound", "unknown_sender"}
    ]
    assert records
    for record in records:
        rendered = f"{record.getMessage()} {record.__dict__}"
        assert "260999999999" not in rendered
        assert WAMID not in rendered
        assert WAMID[:-6] not in rendered
        assert record.__dict__["from_phone_masked"] == "***999"
        assert "from_phone" not in record.__dict__
    inbound = [r for r in records if r.__dict__["event"] == "unknown_inbound"]
    assert inbound[0].__dict__["message_id_tail"] == WAMID[-6:]


def test_unknown_inbound_log_never_contains_message_text(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_text = "my address is Plot 12 Kabulonga and my number is 0977123456"
    payload = _inbound_payload(body=secret_text, sender="260999999999")
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("INFO"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    inbound = [r for r in caplog.records if r.__dict__.get("event") == "unknown_inbound"]
    assert inbound
    for record in inbound:
        rendered = f"{record.getMessage()} {record.__dict__}"
        assert "Kabulonga" not in rendered
        assert "0977123456" not in rendered
        assert "body" not in record.__dict__
        assert record.__dict__["body_length"] == len(secret_text)


def test_verify_hub_signature_unit() -> None:
    body = b'{"test":true}'
    signature = _sign_body(body)
    assert verify_hub_signature(raw_body=body, signature_header=signature, app_secret=APP_SECRET)
    assert not verify_hub_signature(
        raw_body=body,
        signature_header="sha256=deadbeef",
        app_secret=APP_SECRET,
    )


def _post_failed_status(webhook_client: TestClient) -> None:
    body = json.dumps(_status_payload(status="failed")).encode("utf-8")
    response = webhook_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_body(body),
        },
    )
    assert response.status_code == 200


def test_failed_digest_falls_back_to_email_never_sms(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(
        whatsapp_message_id=WAMID,
        event_type="vendor_weekly_digest",
        entity_id="vendor-1",
        template="vendor_weekly_digest",
        recipient_key="owner_user_id",
    )
    store.seed_profile()

    _post_failed_status(webhook_client)

    channels = [row["channel"] for row in store.outbox.values() if row["channel"] != "whatsapp"]
    assert "sms" not in channels
    assert channels in ([], ["email"])


def test_failed_digest_with_email_off_enqueues_nothing(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    store.seed_outbox(
        whatsapp_message_id=WAMID,
        event_type="vendor_weekly_digest",
        entity_id="vendor-1",
        template="vendor_weekly_digest",
        recipient_key="owner_user_id",
    )
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": True, "email": False})

    _post_failed_status(webhook_client)

    assert [row for row in store.outbox.values() if row["channel"] != "whatsapp"] == []


@pytest.mark.parametrize(
    ("template", "wanted"), [("order_confirmed", ["email"]), ("review_request", [])]
)
def test_a_failure_reported_later_leaves_email_for_order_messages_only(
    webhook_client: TestClient, store: InMemoryStore, template: str, wanted: list[str]
) -> None:
    store.seed_outbox(
        whatsapp_message_id=WAMID, event_type=template, entity_id="ord-test-1", template=template
    )
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": False})

    _post_failed_status(webhook_client)

    others = [row["channel"] for row in store.outbox.values() if row["channel"] != "whatsapp"]
    assert others == wanted


def test_failed_marketing_message_after_stop_enqueues_no_fallback(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    # STOP sets notif_prefs.whatsapp = false: no marketing follow-up on any channel.
    store.seed_outbox(
        whatsapp_message_id=WAMID,
        event_type="review_request",
        entity_id="ord-test-1",
        template="review_request",
    )
    store.seed_profile(notif_prefs={"whatsapp": False, "sms": True, "email": True})

    _post_failed_status(webhook_client)

    assert [row for row in store.outbox.values() if row["channel"] != "whatsapp"] == []


def test_failed_vendor_message_respects_vendor_sms_preference(
    webhook_client: TestClient,
    store: InMemoryStore,
) -> None:
    # Vendor-addressed rows carry owner_user_id, not recipient_id; their prefs were
    # never read, so a vendor who turned SMS off still got the SMS fallback.
    store.seed_outbox(
        whatsapp_message_id=WAMID,
        event_type="vendor_new_order",
        entity_id="ord-test-1",
        template="vendor_new_order",
        recipient_key="owner_user_id",
    )
    store.seed_profile(notif_prefs={"whatsapp": True, "sms": False, "email": True})

    _post_failed_status(webhook_client)

    assert not [row for row in store.outbox.values() if row["channel"] == "sms"]


def test_dedupe_log_fields_never_hold_a_full_message_id() -> None:
    from app.services.notifications.dedupe import dedupe_log_fields

    wamid = "wamid.HBgMMjYwOTcxNzE1MjcwFQIAEhggQUJDREVGMTIzNDU2"
    fields = dedupe_log_fields(f"opt_confirmation:{wamid}:whatsapp")
    assert fields["dedupe_event_type"] == "opt_confirmation"
    assert len(str(fields["dedupe_entity_hash"])) == 12
    assert wamid[-6:] not in str(fields)
    assert dedupe_log_fields("bad") == {"dedupe_event_type": None, "dedupe_entity_hash": None}


@pytest.mark.parametrize(
    "message",
    [
        {"id": "wamid.n1", "type": "text", "text": {"body": "orders"}},
        {"id": "wamid.n2", "from": "US.13491208655", "type": "text", "text": {"body": "orders"}},
        {"id": "wamid.n3", "from": "", "type": "text", "text": {"body": "orders"}},
    ],
)
def test_a_message_without_a_phone_number_reaches_no_vendor_step(
    message: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.routers import webhooks_whatsapp
    from app.services.whatsapp import inbound

    counted: list[str] = []

    def _bump(**kwargs: Any) -> tuple[bool, int]:
        counted.append(kwargs["key"])
        return True, 0

    def _lane(*_a: Any, **_k: Any) -> bool:
        raise AssertionError("no vendor lane may run")

    monkeypatch.setattr(inbound, "flag_enabled", lambda *_a: True)
    monkeypatch.setattr("app.services.whatsapp.guard.bump_rate_counter", _bump)
    monkeypatch.setattr(inbound, "handle_confirmation", _lane)
    monkeypatch.setattr(inbound, "handle_vendor_menu", _lane)
    monkeypatch.setattr(webhooks_whatsapp, "_handle_opt_keyword", lambda *_a, **_k: False)
    fresh = {**message, "timestamp": str(int(datetime.now(UTC).timestamp()))}
    webhooks_whatsapp._process_messages(object(), [fresh])
    assert counted == []


def test_unmatched_status_error_code_survives_the_json_log_formatter(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """JsonFormatter prints only a fixed list of extras, so the code must be in the message."""
    from app.logging import JsonFormatter

    payload = _status_payload(message_id=WAMID, status="failed")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status["errors"] = [
        {
            "code": 131049,
            "title": "Message not delivered to maintain healthy ecosystem engagement",
            "message": f"details for {PHONE_WA}",
            "error_data": {"details": f"recipient {PHONE_WA}"},
        }
    ]
    status["pricing"] = {"category": "authentication", "billable": True}
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    assert len(records) == 1
    line = JsonFormatter().format(records[0])
    parsed = json.loads(line)
    message = parsed["message"]
    assert "status=failed" in message
    assert f"id_tail={WAMID[-6:]}" in message
    assert "meta_ts=1710000000" in message
    assert "category=authentication" in message
    assert "131049:Message not delivered" in message
    for secret in (PHONE_WA, WAMID, WAMID[:-6], "details for"):
        assert secret not in line


def test_unmatched_status_message_handles_missing_fields(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.logging import JsonFormatter

    payload = _status_payload(message_id="wamid.NONE", status="sent")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status.pop("timestamp")
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    message = json.loads(JsonFormatter().format(records[0]))["message"]
    assert "status=sent" in message
    assert "meta_ts=None" in message
    assert "meta_errors=none" in message


def test_unmatched_status_title_cannot_forge_a_log_line_or_leak_a_number(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.logging import JsonFormatter

    payload = _status_payload(message_id=WAMID, status="failed")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status["errors"] = [
        {
            "code": 131026,
            "title": f'Bad\n{{"level":"ERROR"}} meta_ts=1 id_tail=EVIL to {PHONE_WA}\r\x00',
        }
    ]
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    line = JsonFormatter().format(records[0])
    assert "\n" not in line
    message = json.loads(line)["message"]
    for char in ('"', "{", "}", "\n", "\r", "\x00", "="):
        assert char not in message.split("meta_errors=", 1)[1]
    assert PHONE_WA not in line
    assert message.count("id_tail=") == 1
    assert message.count("meta_ts=") == 1
    assert "131026:Bad" in message


_HOSTILE_TITLES = [
    "260 970 000 001",
    "+260-970-000-001",
    "260.970.000.001",
    "(260) 97 000 0001",
    "260,970,000,001",
    "260_970_000_001",
    "2 6 0 9 7 0 0 0 0 0 0 1",
    "260970\u200b000001",
    f"see {WAMID} please",
    "260970000001",
]


@pytest.mark.parametrize("title", _HOSTILE_TITLES)
def test_unmatched_status_title_masks_numbers_and_ids_in_line_and_record(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
    title: str,
) -> None:
    from app.logging import JsonFormatter

    payload = _status_payload(message_id=WAMID, status="failed")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status["errors"] = [{"code": 131026, "title": title}]
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    records = [r for r in caplog.records if "unknown outbox message" in r.getMessage()]
    line = JsonFormatter().format(records[0])
    record_titles = " ".join(str(e["title"]) for e in records[0].__dict__["meta_errors"])
    for text in (line, record_titles):
        digits_only = "".join(ch for ch in text if ch.isdigit())
        assert "260970000001" not in digits_only.replace("131026", "")
        assert "wamid" not in text.lower()
        assert WAMID[:-6] not in text
    assert "131026" in line


def test_unmatched_status_keeps_a_normal_title_readable() -> None:
    from app.routers.webhooks_whatsapp import _log_safe

    assert _log_safe("Error 131049 on 24 hours", 120) == "Error 131049 on 24 hours"


def test_unmatched_status_caps_numeric_fields_and_cleans_status_extra(
    webhook_client: TestClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = _status_payload(message_id=WAMID, status="Failed\n260970000001")
    status = payload["entry"][0]["changes"][0]["value"]["statuses"][0]
    status["timestamp"] = "260970000001"
    status["errors"] = [{"code": 260970000001, "title": "x"}]
    body = json.dumps(payload).encode("utf-8")

    with caplog.at_level("WARNING"):
        webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    record = [r for r in caplog.records if "unknown outbox message" in r.getMessage()][0]
    rendered = f"{record.getMessage()} {record.__dict__['status']} {record.__dict__['meta_errors']}"
    assert "260970000001" not in rendered
    assert "meta_ts=None" in record.getMessage()
    assert "\n" not in record.__dict__["status"]


def _inbound_without_phone(*, body: str, variant: str) -> dict[str, Any]:
    payload = _inbound_payload(body=body)
    message = payload["entry"][0]["changes"][0]["value"]["messages"][0]
    if variant == "missing":
        message.pop("from")
    elif variant == "empty":
        message["from"] = ""
    elif variant == "no_digits":
        message["from"] = "unknown"
    elif variant == "null":
        message["from"] = None
    elif variant == "username_only":
        message.pop("from")
        message["from_user_id"] = "US.13491208655302741918"
        message["user_id"] = "US.13491208655302741918"
    payload["entry"][0]["changes"][0]["value"]["contacts"] = [{"profile": {"name": "Test"}}]
    return payload


@pytest.mark.parametrize("variant", ["missing", "empty", "no_digits", "null", "username_only"])
@pytest.mark.parametrize("keyword", ["STOP", "stop ", "START", "Hello, where is my order?"])
def test_inbound_without_a_phone_number_changes_nothing(
    webhook_client: TestClient,
    store: InMemoryStore,
    caplog: pytest.LogCaptureFixture,
    variant: str,
    keyword: str,
) -> None:
    store.seed_profile()
    before = copy.deepcopy(store.profiles)
    body = json.dumps(_inbound_without_phone(body=keyword, variant=variant)).encode("utf-8")

    with caplog.at_level("INFO"):
        response = webhook_client.post(
            "/webhooks/whatsapp",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(body),
            },
        )

    assert response.status_code == 200
    assert store.profiles == before
    assert store.profile_updates == 0
    assert store.outbox_inserts == 0
    assert store.inbound == {}
    rendered = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert "US.13491208655302741918" not in rendered
