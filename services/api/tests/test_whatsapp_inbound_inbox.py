from __future__ import annotations

import copy
import hashlib
import hmac
import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services import whatsapp_inbound_inbox as inbox
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient
from tests.rls.conftest import PgConn

APP_SECRET = "test-app-secret"
PHONE_WA = "260971234567"
ADMIN_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
CUSTOMER_USER = "cccccccc-cccc-cccc-cccc-cccccccccccc"


class _FakeQuery:
    def __init__(self, store: InMemoryStore, table: str) -> None:
        self._store = store
        self._table = table
        self._operation = "select"
        self._filters: list[tuple[str, str, Any]] = []
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._payload: dict[str, Any] | None = None
        self._single = False

    def select(self, *_columns: str, count: str | None = None) -> _FakeQuery:
        self._operation = "select"
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _FakeQuery:
        self._operation = "insert"
        self._payload = payload[0] if isinstance(payload, list) else payload
        return self

    def update(self, payload: dict[str, Any]) -> _FakeQuery:
        self._operation = "update"
        self._payload = payload
        return self

    def delete(self) -> _FakeQuery:
        self._operation = "delete"
        return self

    def eq(self, column: str, value: Any) -> _FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def is_(self, column: str, value: str) -> _FakeQuery:
        self._filters.append(("is", column, value))
        return self

    def order(self, column: str, *, desc: bool = False) -> _FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, value: int) -> _FakeQuery:
        self._limit = value
        return self

    def maybe_single(self) -> _FakeQuery:
        self._single = True
        return self

    def execute(self) -> MagicMock:
        if self._table == inbox.TABLE:
            if self._operation == "insert":
                assert self._payload is not None
                row = self._store.insert_message(self._payload)
                return MagicMock(data=[row] if row else None)
            if self._operation == "update":
                assert self._payload is not None
                updated = self._store.update_messages(self._filters, self._payload)
                return MagicMock(data=updated)
            if self._operation == "delete":
                deleted = self._store.delete_messages(self._filters)
                return MagicMock(data=deleted)
            rows = self._store.select_messages(
                self._filters,
                self._order,
                self._limit,
                self._single,
            )
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "feature_flags":
            rows = [copy.deepcopy(r) for r in self._store.feature_flags if self._match(r)]
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "platform_config":
            rows = [copy.deepcopy(r) for r in self._store.platform_config if self._match(r)]
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "notification_outbox":
            if self._operation == "insert":
                assert self._payload is not None
                row = self._store.insert_outbox(self._payload)
                return MagicMock(data=[row] if row else None)
            return MagicMock(data=[])

        if self._table == "user_roles":
            rows = [r for r in self._store.user_roles if self._match(r)]
            return MagicMock(data=rows)

        raise AssertionError(f"unexpected table {self._table}")

    def _match(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            if op == "eq" and row.get(column) != value:
                return False
            if op == "is" and value == "null" and row.get(column) is not None:
                return False
        return True


class InMemoryStore:
    def __init__(self) -> None:
        self.messages: dict[str, dict[str, Any]] = {}
        self.outbox: dict[str, dict[str, Any]] = {}
        self.feature_flags = [{"flag": inbox.FLAG, "enabled": False}]
        self.platform_config = [
            {"key": inbox.CONFIG_ALERT_EMAIL, "value": "founder@example.com"},
            {
                "key": inbox.CONFIG_INBOX_URL,
                "value": "https://admin.vergeo5.com/",
            },
        ]
        self.user_roles = [
            {"user_id": ADMIN_ID, "role": "admin"},
            {"user_id": CUSTOMER_USER, "role": "customer"},
        ]

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)

    def rpc(self, name: str, params: dict[str, Any] | None = None) -> MagicMock:
        if name == "list_whatsapp_inbound_conversations":
            limit = int((params or {}).get("p_limit") or 50)
            return MagicMock(data=self.list_conversations_rpc(limit))
        raise AssertionError(f"unexpected rpc {name}")

    def list_conversations_rpc(self, limit: int) -> list[dict[str, Any]]:
        rows = sorted(
            self.messages.values(),
            key=lambda row: str(row.get("created_at") or ""),
            reverse=True,
        )
        by_peer: dict[str, dict[str, Any]] = {}
        unread: dict[str, int] = {}
        for row in rows:
            peer = str(row.get("peer_phone") or "")
            if not peer:
                continue
            if row.get("direction") == "inbound" and row.get("read_at") is None:
                unread[peer] = unread.get(peer, 0) + 1
            if peer not in by_peer:
                by_peer[peer] = {
                    "peer_phone": peer,
                    "last_message_at": row.get("created_at"),
                    "last_preview": str(row.get("body_text") or "")[:120],
                    "unread_count": unread.get(peer, 0),
                }
        for peer, count in unread.items():
            if peer in by_peer:
                by_peer[peer]["unread_count"] = count
        ordered = sorted(
            by_peer.values(),
            key=lambda item: str(item.get("last_message_at") or ""),
            reverse=True,
        )
        return ordered[:limit]

    def insert_message(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        idem = payload.get("idempotency_key")
        if idem:
            for existing in self.messages.values():
                if existing.get("idempotency_key") == idem:
                    msg = "duplicate key value violates unique constraint"
                    raise RuntimeError(msg)
        wa_id = payload["wa_message_id"]
        if wa_id in self.messages:
            msg = "duplicate key value violates unique constraint"
            raise RuntimeError(msg)
        row_id = str(uuid.uuid4())
        row = {
            "id": row_id,
            **copy.deepcopy(payload),
            "read_at": payload.get("read_at"),
            "created_at": datetime.now(UTC).isoformat(),
        }
        self.messages[wa_id] = row
        return copy.deepcopy(row)

    def select_messages(
        self,
        filters: list[tuple[str, str, Any]],
        order: tuple[str, bool] | None,
        limit: int | None,
        single: bool,
    ) -> list[dict[str, Any]]:
        rows = list(self.messages.values())
        for op, column, value in filters:
            if op == "eq":
                rows = [r for r in rows if r.get(column) == value]
            if op == "is" and value == "null":
                rows = [r for r in rows if r.get(column) is None]
        if order:
            column, desc = order
            rows.sort(key=lambda r: str(r.get(column, "")), reverse=desc)
        if limit is not None:
            rows = rows[:limit]
        if single:
            return rows[:1]
        return [copy.deepcopy(r) for r in rows]

    def update_messages(
        self, filters: list[tuple[str, str, Any]], payload: dict[str, Any]
    ) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for wa_id, row in list(self.messages.items()):
            ok = True
            for op, col, val in filters:
                if op == "eq" and row.get(col) != val:
                    ok = False
                if op == "is" and val == "null" and row.get(col) is not None:
                    ok = False
            if ok:
                row.update(copy.deepcopy(payload))
                updated.append(copy.deepcopy(row))
                new_wa_id = row.get("wa_message_id")
                if isinstance(new_wa_id, str) and new_wa_id != wa_id:
                    self.messages[new_wa_id] = row
                    del self.messages[wa_id]
        return updated

    def delete_messages(self, filters: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        to_delete: list[str] = []
        for wa_id, row in self.messages.items():
            ok = True
            for op, col, val in filters:
                if op == "eq" and row.get(col) != val:
                    ok = False
            if ok:
                to_delete.append(wa_id)
        deleted: list[dict[str, Any]] = []
        for wa_id in to_delete:
            deleted.append(copy.deepcopy(self.messages.pop(wa_id)))
        return deleted

    def insert_outbox(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        key = payload["dedupe_key"]
        if key in self.outbox:
            return None
        row_id = str(uuid.uuid4())
        row = {"id": row_id, **copy.deepcopy(payload)}
        self.outbox[key] = row
        return row


def _sign_body(body: bytes) -> str:
    digest = hmac.new(APP_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _inbound_payload(*, body: str, message_id: str = "wamid.inbound-1") -> dict[str, Any]:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": PHONE_WA,
                                    "id": message_id,
                                    "text": {"body": body},
                                    "type": "text",
                                }
                            ]
                        }
                    }
                ]
            }
        ],
    }


@pytest.fixture
def store() -> InMemoryStore:
    return InMemoryStore()


@pytest.fixture
def api_client(
    store: InMemoryStore,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("WHATSAPP_APP_SECRET", APP_SECRET)
    monkeypatch.setattr(
        "app.routers.admin_whatsapp_inbox.bump_rate_counter",
        lambda **kwargs: (True, 0),
    )

    service_wrapper = MagicMock(spec=SupabaseServiceClient)
    service_wrapper.client = store

    app = create_app()

    async def _admin_user() -> Any:
        from app.core.auth import CurrentUser

        return CurrentUser(id=ADMIN_ID, roles=frozenset({"admin"}), token="t")

    async def _customer_user() -> Any:
        from app.core.auth import CurrentUser

        return CurrentUser(id=CUSTOMER_USER, roles=frozenset({"customer"}), token="t")

    from app.core import auth as auth_mod

    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    app.dependency_overrides[auth_mod.get_current_user] = _admin_user

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def test_flag_off_drops_inbound_like_today(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = False
    body = json.dumps(_inbound_payload(body="Hello support")).encode()
    response = api_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)},
    )
    assert response.status_code == 200
    assert store.messages == {}
    assert store.outbox == {}


def test_flag_on_stores_inbound_and_alerts(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = True
    body = json.dumps(_inbound_payload(body="Need help with my order")).encode()
    response = api_client.post(
        "/webhooks/whatsapp",
        content=body,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)},
    )
    assert response.status_code == 200
    assert len(store.messages) == 1
    assert len(store.outbox) == 1
    row = next(iter(store.messages.values()))
    assert row["direction"] == "inbound"
    outbox_row = next(iter(store.outbox.values()))
    assert outbox_row["template"] == inbox.ALERT_TEMPLATE
    assert "Need help" not in str(outbox_row["payload"])


def test_duplicate_webhook_not_double_stored(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = True
    payload = _inbound_payload(body="Same message", message_id="wamid.dup-1")
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "X-Hub-Signature-256": _sign_body(body)}
    first = api_client.post("/webhooks/whatsapp", content=body, headers=headers)
    second = api_client.post("/webhooks/whatsapp", content=body, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 200
    assert len(store.messages) == 1
    assert len(store.outbox) == 1


def test_non_admin_denied_on_reply(store: InMemoryStore, monkeypatch: pytest.MonkeyPatch) -> None:
    store.feature_flags[0]["enabled"] = True
    store.insert_message(
        {
            "wa_message_id": "wamid.in-1",
            "peer_phone": PHONE_WA,
            "direction": "inbound",
            "body_text": "Hi",
        }
    )
    monkeypatch.setenv("WHATSAPP_APP_SECRET", APP_SECRET)
    service_wrapper = MagicMock(spec=SupabaseServiceClient)
    service_wrapper.client = store
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper

    from app.core.auth import CurrentUser, get_current_user

    async def _customer() -> CurrentUser:
        return CurrentUser(id=CUSTOMER_USER, roles=frozenset({"customer"}), token="t")

    app.dependency_overrides[get_current_user] = _customer

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/admin/support/whatsapp/reply",
            headers={"Authorization": "Bearer test"},
            json={
                "message_id": str(uuid.uuid4()),
                "peer_phone": PHONE_WA,
                "body": "We can help",
            },
        )
        assert response.status_code == 403
    app.dependency_overrides.clear()


def test_outside_window_reply_rejected(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = True
    old_time = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    store.messages["wamid.old"] = {
        "id": str(uuid.uuid4()),
        "wa_message_id": "wamid.old",
        "peer_phone": PHONE_WA,
        "direction": "inbound",
        "body_text": "Old",
        "read_at": None,
        "created_at": old_time,
    }
    response = api_client.post(
        "/admin/support/whatsapp/reply",
        headers={"Authorization": "Bearer test"},
        json={
            "message_id": str(uuid.uuid4()),
            "peer_phone": PHONE_WA,
            "body": "Too late",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "whatsapp_session_closed"


def test_reply_same_message_id_twice_sends_once(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = True
    store.insert_message(
        {
            "wa_message_id": "wamid.fresh",
            "peer_phone": PHONE_WA,
            "direction": "inbound",
            "body_text": "Hi",
        }
    )
    message_id = str(uuid.uuid4())
    body = {
        "message_id": message_id,
        "peer_phone": PHONE_WA,
        "body": "We are on it",
    }
    with patch(
        "app.services.whatsapp_inbound_inbox._send_whatsapp_text_sync",
        return_value="wamid.out-1",
    ) as send_mock:
        first = api_client.post(
            "/admin/support/whatsapp/reply",
            headers={"Authorization": "Bearer test"},
            json=body,
        )
        second = api_client.post(
            "/admin/support/whatsapp/reply",
            headers={"Authorization": "Bearer test"},
            json=body,
        )
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["deduped"] is True
    assert send_mock.call_count == 1
    outbound = [m for m in store.messages.values() if m["direction"] == "outbound"]
    assert len(outbound) == 1
    assert outbound[0]["idempotency_key"] == f"out-{message_id}"
    assert outbound[0]["wa_message_id"] == "wamid.out-1"


def test_reply_within_window_sends(store: InMemoryStore, api_client: TestClient) -> None:
    store.feature_flags[0]["enabled"] = True
    store.insert_message(
        {
            "wa_message_id": "wamid.fresh",
            "peer_phone": PHONE_WA,
            "direction": "inbound",
            "body_text": "Hi",
        }
    )
    with patch(
        "app.services.whatsapp_inbound_inbox._send_whatsapp_text_sync",
        return_value="wamid.out-1",
    ):
        response = api_client.post(
            "/admin/support/whatsapp/reply",
            headers={"Authorization": "Bearer test"},
            json={
                "message_id": str(uuid.uuid4()),
                "peer_phone": PHONE_WA,
                "body": "We are on it",
            },
        )
    assert response.status_code == 200
    outbound = [m for m in store.messages.values() if m["direction"] == "outbound"]
    assert len(outbound) == 1
    assert outbound[0]["body_text"] == "We are on it"


def test_whatsapp_inbound_admin_reply_rate_scope_accepted(db: PgConn) -> None:
    key = f"wa-inbox-scope-{uuid.uuid4()}"
    try:
        result = db.run(
            "SELECT allowed FROM public.bump_rate_counter("
            f"'whatsapp_inbound_admin_reply', '{key}', interval '1 minute', 5);"
        )
        assert result.ok, result.error
        assert result.rows[-1] == "t"
    finally:
        db.run(f"DELETE FROM public.rate_counters WHERE key = '{key}';")