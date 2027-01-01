from __future__ import annotations

import copy
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.services.notifications import dispatcher as dispatcher_module
from app.services.notifications.adapters.base import FailureKind, NoopAdapter, SendResult
from app.services.notifications.dedupe import (
    build_dedupe_key,
    enqueue_outbox_row,
    is_pending_dispatch,
)
from app.services.notifications.dispatcher import (
    NotificationDispatcher,
    compute_backoff_seconds,
    failure_reason,
    resolve_channel,
)
from app.supabase_client import SupabaseServiceClient
from fastapi.testclient import TestClient


class _FakeQuery:
    def __init__(self, store: InMemoryOutboxStore, table: str) -> None:
        self._store = store
        self._table = table
        self._operation = "select"
        self._filters: list[tuple[str, str, Any]] = []
        self._or_filter: str | None = None
        self._order: str | None = None
        self._limit: int | None = None
        self._payload: dict[str, Any] | None = None
        self._single = False

    def select(self, *_columns: str) -> _FakeQuery:
        self._operation = "select"
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> _FakeQuery:
        self._operation = "insert"
        if isinstance(payload, list):
            self._payload = payload[0]
        else:
            self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> _FakeQuery:
        self._operation = "update"
        self._payload = payload
        return self

    def eq(self, column: str, value: Any) -> _FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def or_(self, expression: str) -> _FakeQuery:
        self._or_filter = expression
        return self

    def order(self, column: str) -> _FakeQuery:
        self._order = column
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
            if self._operation == "update":
                assert self._payload is not None
                updated = self._store.update_outbox(self._filters, self._payload)
                return MagicMock(data=updated)
            rows = self._store.select_outbox(
                filters=self._filters,
                or_filter=self._or_filter,
                order=self._order,
                limit=self._limit,
                single=self._single,
            )
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "profiles":
            rows = self._store.select_profiles(self._filters, single=self._single)
            if self._single:
                return MagicMock(data=rows[0] if rows else None)
            return MagicMock(data=rows)

        if self._table == "feature_flags":
            flag = next((v for op, k, v in self._filters if op == "eq" and k == "flag"), None)
            enabled = self._store.flags.get(str(flag))
            return MagicMock(data=[] if enabled is None else [{"enabled": enabled}])

        if self._table == "orders":
            # The last-moment order check: this store holds no orders, so none is out of date.
            return MagicMock(data=None)
        raise AssertionError(f"Unexpected table: {self._table}")


class InMemoryOutboxStore:
    def __init__(self) -> None:
        self.outbox: dict[str, dict[str, Any]] = {}
        self.profiles: dict[str, dict[str, Any]] = {}
        self.flags: dict[str, bool] = {}
        self.user_emails: dict[str, str] = {}
        self.last_pending_query: dict[str, Any] | None = None
        # Mirror the supabase client's auth.admin surface used by lookup_user_email.
        self.auth = SimpleNamespace(admin=SimpleNamespace(get_user_by_id=self._get_user_by_id))

    def _get_user_by_id(self, user_id: str) -> SimpleNamespace:
        email = self.user_emails.get(user_id)
        return SimpleNamespace(user=SimpleNamespace(email=email) if email is not None else None)

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self, name)

    def insert_outbox(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        dedupe_key = payload["dedupe_key"]
        if any(row["dedupe_key"] == dedupe_key for row in self.outbox.values()):
            return None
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

    def update_outbox(
        self,
        filters: list[tuple[str, str, Any]],
        payload: dict[str, Any],
    ) -> list[dict[str, Any]]:
        updated: list[dict[str, Any]] = []
        for _row_id, row in self.outbox.items():
            if not self._matches(row, filters):
                continue
            row.update(copy.deepcopy(payload))
            row["updated_at"] = datetime.now(UTC).isoformat()
            updated.append(copy.deepcopy(row))
        return updated

    def select_outbox(
        self,
        *,
        filters: list[tuple[str, str, Any]],
        or_filter: str | None,
        order: str | None,
        limit: int | None,
        single: bool,
    ) -> list[dict[str, Any]]:
        if or_filter is not None:
            self.last_pending_query = {
                "filters": list(filters),
                "or_filter": or_filter,
                "order": order,
                "limit": limit,
            }

        rows = [copy.deepcopy(row) for row in self.outbox.values() if self._matches(row, filters)]
        if or_filter is not None:
            now_iso = or_filter.split("next_retry_at.lte.")[-1]
            now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
            rows = [
                row
                for row in rows
                if row.get("next_retry_at") is None or _parse_ts(row["next_retry_at"]) <= now
            ]

        if order:
            rows.sort(key=lambda row: row.get(order) or "")

        if limit is not None:
            rows = rows[:limit]

        if single:
            return rows[:1]
        return rows

    def select_profiles(
        self,
        filters: list[tuple[str, str, Any]],
        *,
        single: bool,
    ) -> list[dict[str, Any]]:
        rows = [
            copy.deepcopy(row)
            for row in self.profiles.values()
            if self._matches({"id": row["id"], **row}, filters)
        ]
        if single:
            return rows[:1]
        return rows

    @staticmethod
    def _matches(row: dict[str, Any], filters: list[tuple[str, str, Any]]) -> bool:
        for op, column, value in filters:
            if op != "eq":
                raise AssertionError(f"Unsupported filter op: {op}")
            field, _, key = column.partition("->>")
            actual = (row.get(field) or {}).get(key) if key else row.get(column)
            if actual != value:
                return False
        return True


def _parse_ts(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@pytest.fixture
def store() -> InMemoryOutboxStore:
    return InMemoryOutboxStore()


@pytest.fixture
def noop() -> NoopAdapter:
    return NoopAdapter()


@pytest.fixture
def dispatcher(store: InMemoryOutboxStore, noop: NoopAdapter) -> NotificationDispatcher:
    service = SupabaseServiceClient(MagicMock())
    service._client = store  # type: ignore[assignment]
    return NotificationDispatcher(
        service,
        {"whatsapp": noop, "sms": noop, "email": noop},
        batch_size=10,
        max_attempts=3,
        backoff_base_seconds=60,
        channel_pace_seconds={"whatsapp": 0, "sms": 0, "email": 0},
    )


def _seed_row(
    store: InMemoryOutboxStore,
    *,
    event_type: str,
    entity_id: str,
    channel: str = "whatsapp",
    payload: dict[str, Any] | None = None,
    attempts: int = 0,
    next_retry_at: str | None = None,
    template: str = "order_confirmed",
) -> dict[str, Any]:
    row = enqueue_outbox_row(
        store,
        event_type=event_type,
        entity_id=entity_id,
        channel=channel,
        template=template,
        payload=payload or {"recipient_id": "user-1", "entity_id": entity_id},
    )
    assert row is not None
    row_id = row["id"]
    store.outbox[row_id]["attempts"] = attempts
    store.outbox[row_id]["next_retry_at"] = next_retry_at
    return store.outbox[row_id]


@pytest.mark.asyncio
async def test_crash_mid_batch_replay_no_double_send(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    _seed_row(store, event_type="order_confirmed", entity_id="ord-1")
    _seed_row(store, event_type="order_confirmed", entity_id="ord-2")
    _seed_row(store, event_type="order_confirmed", entity_id="ord-3")

    original_mark_sent = dispatcher.mark_sent
    sent_count = 0

    def crash_after_two(row_id: str, **kwargs: Any) -> bool:
        nonlocal sent_count
        result = original_mark_sent(row_id, **kwargs)
        if result:
            sent_count += 1
            if sent_count == 2:
                raise RuntimeError("crash mid-batch")
        return result

    dispatcher.mark_sent = crash_after_two  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="crash mid-batch"):
        await dispatcher.run_batch()

    assert len(noop.sent) == 2
    sent_rows = [row for row in store.outbox.values() if row["status"] == "sent"]
    assert len(sent_rows) == 2

    stats = await dispatcher.run_batch()
    assert stats.sent == 1
    assert len(noop.sent) == 3
    dedupe_keys = {message.dedupe_key for message in noop.sent}
    assert len(dedupe_keys) == 3


def test_dedupe_collision_honored(store: InMemoryOutboxStore) -> None:
    first = enqueue_outbox_row(
        store,
        event_type="payment_received",
        entity_id="pay-1",
        channel="whatsapp",
        template="payment_received",
        payload={"recipient_id": "user-1"},
    )
    duplicate = enqueue_outbox_row(
        store,
        event_type="payment_received",
        entity_id="pay-1",
        channel="whatsapp",
        template="payment_received",
        payload={"recipient_id": "user-1"},
    )
    assert first is not None
    assert duplicate is None
    assert len(store.outbox) == 1


def test_build_dedupe_key_format() -> None:
    assert build_dedupe_key("order_confirmed", "ord-99", "sms") == "order_confirmed:ord-99:sms"


@pytest.mark.asyncio
async def test_backoff_schedule_increments_attempts_and_next_retry_at(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    failing = NoopAdapter(
        failures={
            build_dedupe_key("order_shipped", "ord-7", "whatsapp"): SendResult(
                success=False,
                failure_kind=FailureKind.RETRYABLE,
                message="upstream timeout",
            )
        }
    )
    dispatcher._adapters["whatsapp"] = failing

    row = _seed_row(store, event_type="order_shipped", entity_id="ord-7")
    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)

    stats = await dispatcher.run_batch(now=now)
    assert stats.retried == 1

    updated = store.outbox[row["id"]]
    assert updated["attempts"] == 1
    assert updated["status"] == "pending"
    assert updated["next_retry_at"] == (now + timedelta(seconds=60)).isoformat()

    updated["next_retry_at"] = (now - timedelta(seconds=1)).isoformat()
    stats = await dispatcher.run_batch(now=now + timedelta(seconds=120))
    assert stats.retried == 1
    updated = store.outbox[row["id"]]
    assert updated["attempts"] == 2
    assert updated["next_retry_at"] == (now + timedelta(seconds=120 + 120)).isoformat()


def test_compute_backoff_schedule() -> None:
    assert compute_backoff_seconds(1, base_seconds=60) == 60
    assert compute_backoff_seconds(2, base_seconds=60) == 120
    assert compute_backoff_seconds(3, base_seconds=60) == 240


@pytest.mark.asyncio
async def test_permanent_failure_dead_letters_after_max_attempts(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    dedupe = build_dedupe_key("order_delivered", "ord-9", "whatsapp")
    failing = NoopAdapter(
        failures={
            dedupe: SendResult(
                success=False,
                failure_kind=FailureKind.RETRYABLE,
                message="temporary",
            )
        }
    )
    dispatcher._adapters["whatsapp"] = failing
    row = _seed_row(store, event_type="order_delivered", entity_id="ord-9", attempts=2)
    now = datetime(2026, 7, 8, 8, 0, tzinfo=UTC)

    stats = await dispatcher.run_batch(now=now)
    assert stats.failed == 1

    updated = store.outbox[row["id"]]
    assert updated["status"] == "failed"
    assert updated["attempts"] == 3
    assert updated["next_retry_at"] is None


@pytest.mark.asyncio
async def test_permanent_failure_routes_immediately_to_dead_letter(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    dedupe = build_dedupe_key("kyc_rejected", "kyc-1", "email")
    failing = NoopAdapter(
        failures={
            dedupe: SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="invalid recipient",
            )
        }
    )
    dispatcher._adapters["email"] = failing
    row = _seed_row(store, event_type="kyc_rejected", entity_id="kyc-1", channel="email")

    stats = await dispatcher.run_batch()
    assert stats.failed == 1
    assert store.outbox[row["id"]]["status"] == "failed"
    assert store.outbox[row["id"]]["attempts"] == 1


@pytest.mark.asyncio
async def test_email_channel_injects_recipient_email_from_auth_users(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """An email row with no address gets the recipient's auth.users email injected."""
    store.user_emails["user-1"] = "buyer@example.com"
    _seed_row(store, event_type="payment_receipt", entity_id="ord-9", channel="email")

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert len(noop.sent) == 1
    assert noop.sent[0].channel == "email"
    assert noop.sent[0].payload["email"] == "buyer@example.com"


@pytest.mark.asyncio
async def test_email_via_prefs_redirect_injects_email(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """A whatsapp row that prefs redirect to email is still addressed (resolved channel)."""
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "notif_prefs": {"whatsapp": False, "sms": False, "email": True},
    }
    store.user_emails["user-1"] = "buyer@example.com"
    _seed_row(store, event_type="order_confirmed", entity_id="ord-10", channel="whatsapp")

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert noop.sent[0].channel == "email"
    assert noop.sent[0].payload["email"] == "buyer@example.com"


@pytest.mark.asyncio
async def test_email_channel_without_resolved_email_still_processes(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """No auth.users email on file → nothing injected; the whatsapp/sms legs are untouched."""
    _seed_row(store, event_type="payment_receipt", entity_id="ord-11", channel="email")

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert "email" not in noop.sent[0].payload


def test_pending_lookup_uses_status_and_next_retry_at_index(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    now = datetime(2026, 7, 8, 10, 0, tzinfo=UTC)
    dispatcher.fetch_pending_rows(now=now)

    assert store.last_pending_query is not None
    filters = store.last_pending_query["filters"]
    assert ("eq", "status", "pending") in filters
    or_filter = store.last_pending_query["or_filter"]
    assert or_filter.startswith("next_retry_at.is.null,next_retry_at.lte.")
    assert store.last_pending_query["limit"] == 10


def test_is_pending_dispatch_guard() -> None:
    assert is_pending_dispatch({"status": "pending", "payload": {}})
    assert not is_pending_dispatch({"status": "sent", "payload": {}})
    assert not is_pending_dispatch({"status": "pending", "payload": {"_delivered": True}})


def test_resolve_channel_honors_prefs_and_defaults() -> None:
    assert resolve_channel("whatsapp", None) == "whatsapp"
    assert resolve_channel("whatsapp", {"whatsapp": False, "sms": True}) == "email"
    # A row queued as SMS before SMS was parked goes out by email, never back to WhatsApp.
    assert resolve_channel("sms", None) == "email"
    assert resolve_channel("email", {"whatsapp": False, "sms": False, "email": False}) == "email"
    assert resolve_channel("whatsapp", {"whatsapp": False, "sms": False, "email": False}) == "email"


@pytest.mark.asyncio
async def test_marketing_row_suppressed_when_all_channels_disabled(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {
            "whatsapp": False,
            "sms": False,
            "email": False,
            "review_request": True,
        },
    }
    row = enqueue_outbox_row(
        store,
        event_type="review_request",
        entity_id="ord-1",
        channel="whatsapp",
        template="review_request",
        payload={"recipient_id": "user-1"},
    )
    assert row is not None

    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    stats = await dispatcher.run_batch(now=now)

    assert stats.skipped == 1
    assert len(noop.sent) == 0
    updated = store.outbox[row["id"]]
    assert updated["status"] == "sent"
    assert updated["payload"]["_suppressed"] is True
    assert updated["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_transactional_row_still_sends_when_all_channels_disabled(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"whatsapp": False, "sms": False, "email": False},
    }
    row = enqueue_outbox_row(
        store,
        event_type="otp_login",
        entity_id="otp-1",
        channel="whatsapp",
        template="otp_login",
        payload={"recipient_id": "user-1", "otp_code": "123456", "to": "+260970000000"},
    )
    assert row is not None

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert len(noop.sent) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("email_on", [True, False])
@pytest.mark.parametrize(
    ("template", "channel"),
    [("order_shipped", "email"), ("compliance_confirmation", "whatsapp")],
)
async def test_after_stop_order_updates_go_by_email_and_the_answer_to_stop_does_not(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    template: str,
    channel: str,
    email_on: bool,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"whatsapp": False, "sms": True, "email": email_on},
    }
    enqueue_outbox_row(
        store,
        event_type=template,
        entity_id="ord-9",
        channel="whatsapp",
        template=template,
        payload={"recipient_id": "user-1"},
    )

    await dispatcher.run_batch()

    assert [message.channel for message in noop.sent] == [channel]


@pytest.mark.asyncio
async def test_marketing_falls_back_to_enabled_channel(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {
            "whatsapp": False,
            "sms": True,
            "email": False,
            "review_request": True,
        },
    }
    row = enqueue_outbox_row(
        store,
        event_type="review_request",
        entity_id="ord-2",
        channel="whatsapp",
        template="review_request",
        payload={"recipient_id": "user-1"},
    )
    assert row is not None

    now = datetime(2026, 7, 8, 12, 0, tzinfo=UTC)
    stats = await dispatcher.run_batch(now=now)

    # Marketing never uses SMS, even when SMS is the only enabled channel.
    assert stats.sent == 0
    assert noop.sent == []
    assert store.outbox[row["id"]]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.fixture
def dispatch_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("INTERNAL_DISPATCH_TOKEN", "test-internal-token")
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_internal_dispatch_requires_token(dispatch_client: TestClient) -> None:
    response = dispatch_client.post("/internal/dispatch/tick")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_internal_dispatch_accepts_valid_token(
    dispatch_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.routers import internal_dispatch as internal_dispatch_module

    async def fake_run_batch(*_args: Any, **_kwargs: Any) -> Any:
        from app.services.notifications.dispatcher import DispatchStats

        return DispatchStats(processed=0, sent=0, failed=0, skipped=0, retried=0)

    monkeypatch.setattr(internal_dispatch_module, "run_dispatch_batch", fake_run_batch)

    response = dispatch_client.post(
        "/internal/dispatch/tick",
        headers={"X-Internal-Token": "test-internal-token"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "processed": 0,
        "sent": 0,
        "failed": 0,
        "skipped": 0,
        "retried": 0,
    }


@pytest.mark.asyncio
async def test_vendor_owner_payload_without_recipient_id_gets_email(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """KYC rows name the vendor owner as owner_user_id only; they must still be addressed."""
    store.user_emails["owner-1"] = "vendor@example.com"
    _seed_row(
        store,
        event_type="kyc_approved",
        entity_id="kyc-7",
        channel="email",
        payload={
            "vendor_id": "vendor-1",
            "owner_user_id": "owner-1",
            "kyc_record_id": "kyc-7",
            "tier": "t1",
        },
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert noop.sent[0].payload["email"] == "vendor@example.com"


@pytest.mark.asyncio
async def test_vendor_owner_payload_gets_phone_for_whatsapp(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["owner-1"] = {"id": "owner-1", "phone": "+260970000001", "notif_prefs": {}}
    _seed_row(
        store,
        event_type="kyc_under_review",
        entity_id="kyc-8",
        payload={"vendor_id": "vendor-1", "owner_user_id": "owner-1", "kyc_record_id": "kyc-8"},
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert noop.sent[0].payload["to"] == "+260970000001"


@pytest.mark.asyncio
async def test_explicit_recipient_id_wins_over_owner_user_id(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.user_emails["user-1"] = "buyer@example.com"
    store.user_emails["owner-1"] = "vendor@example.com"
    _seed_row(
        store,
        event_type="payment_receipt",
        entity_id="ord-12",
        channel="email",
        payload={"recipient_id": "user-1", "owner_user_id": "owner-1"},
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert noop.sent[0].payload["email"] == "buyer@example.com"


def _seed_digest_row(store: InMemoryOutboxStore) -> None:
    store.user_emails["owner-1"] = "vendor@example.com"
    store.profiles["owner-1"] = {
        "id": "owner-1",
        "phone": "+260970000001",
        "locale": "en",
        "notif_prefs": {"whatsapp": True, "email": True},
        "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
    }
    row = enqueue_outbox_row(
        store,
        event_type="vendor_weekly_digest",
        entity_id="vendor-1-2026-W48",
        channel="whatsapp",
        template="vendor_weekly_digest",
        payload={"recipient_id": "owner-1", "shop_name": "Kabwe Phones", "orders": 2},
    )
    assert row is not None


@pytest.mark.asyncio
async def test_vendor_digest_goes_to_email_when_whatsapp_not_configured(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("WHATSAPP_TOKEN", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"):
        monkeypatch.delenv(name, raising=False)
    _seed_digest_row(store)

    stats = await dispatcher.run_batch(now=datetime(2026, 11, 30, 6, 0, tzinfo=UTC))

    assert (stats.sent, stats.failed, stats.retried) == (1, 0, 0)
    assert [m.channel for m in noop.sent] == ["email"]
    assert noop.sent[0].payload["email"] == "vendor@example.com"
    assert not any(r["channel"] == "sms" for r in store.outbox.values())


@pytest.mark.asyncio
async def test_vendor_digest_stays_on_whatsapp_when_configured(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    _seed_digest_row(store)

    stats = await dispatcher.run_batch(now=datetime(2026, 11, 30, 6, 0, tzinfo=UTC))

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["whatsapp"]


@pytest.mark.asyncio
async def test_vendor_digest_suppressed_when_email_opted_out_and_whatsapp_off(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("WHATSAPP_TOKEN", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"):
        monkeypatch.delenv(name, raising=False)
    _seed_digest_row(store)
    store.profiles["owner-1"]["notif_prefs"] = {"email": False, "sms": False}

    stats = await dispatcher.run_batch(now=datetime(2026, 11, 30, 6, 0, tzinfo=UTC))

    assert (stats.sent, stats.failed) == (0, 0)
    assert noop.sent == []
    row = next(iter(store.outbox.values()))
    assert row["payload"]["suppression_reason"] == "whatsapp_unavailable_email_opt_out"


@pytest.mark.asyncio
@pytest.mark.parametrize("template", ["vendor_onboarding_nudge", "stale_listing_alert"])
async def test_email_only_nudges_skip_whatsapp_even_when_configured(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    template: str,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    store.user_emails["owner-1"] = "vendor@example.com"
    store.profiles["owner-1"] = {
        "id": "owner-1",
        "phone": "+260970000001",
        "locale": "en",
        "notif_prefs": {"email": True},
    }
    row = enqueue_outbox_row(
        store,
        event_type=template,
        entity_id="vendor-1-kyc",
        channel="whatsapp",
        template=template,
        payload={"recipient_id": "owner-1", "shop_name": "Kabwe Phones"},
    )
    assert row is not None

    stats = await dispatcher.run_batch(now=datetime(2026, 11, 30, 10, 0, tzinfo=UTC))

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
@pytest.mark.parametrize("email_on", [True, False])
async def test_an_email_only_order_message_respects_email_switched_off(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    email_on: bool,
) -> None:
    """It has no WhatsApp version, so with email off there is nowhere to send it."""
    only = frozenset({"order_confirmed"})
    monkeypatch.setattr(dispatcher_module, "EMAIL_ONLY_TEMPLATES", only)
    monkeypatch.setattr(dispatcher_module, "EMAIL_WHEN_WHATSAPP_UNAVAILABLE", only)
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    store.user_emails["buyer-1"] = "buyer@example.com"
    store.profiles["buyer-1"] = {
        "id": "buyer-1",
        "phone": "+260970000001",
        "locale": "en",
        "notif_prefs": {"whatsapp": True, "email": email_on},
    }
    enqueue_outbox_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-email-only",
        channel="email",
        template="order_confirmed",
        payload={"recipient_id": "buyer-1"},
    )

    await dispatcher.run_batch(now=datetime(2026, 11, 30, 10, 0, tzinfo=UTC))

    assert [m.channel for m in noop.sent] == (["email"] if email_on else [])
    if not email_on:
        row = next(iter(store.outbox.values()))
        assert row["payload"]["suppression_reason"] == "whatsapp_unavailable_email_opt_out"


async def test_sent_whatsapp_row_stores_provider_message_id_for_delivery_webhook(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    class _WamidAdapter:
        async def send(self, message: Any) -> SendResult:
            return SendResult(success=True, provider_message_id="wamid.ABC123")

    dispatcher._adapters["whatsapp"] = _WamidAdapter()
    row = _seed_row(store, event_type="order_confirmed", entity_id="ord-wamid")

    stats = await dispatcher.run_batch(now=datetime(2026, 7, 8, 12, 0, tzinfo=UTC))

    assert stats.sent == 1
    updated = store.outbox[row["id"]]
    assert updated["status"] == "sent"
    assert updated["payload"]["whatsapp_message_id"] == "wamid.ABC123"


@pytest.mark.asyncio
async def test_sent_row_without_provider_id_keeps_payload_unchanged(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    row = _seed_row(store, event_type="order_confirmed", entity_id="ord-nowamid")
    before = copy.deepcopy(store.outbox[row["id"]]["payload"])

    await dispatcher.run_batch(now=datetime(2026, 7, 8, 12, 0, tzinfo=UTC))

    updated = store.outbox[row["id"]]
    assert updated["status"] == "sent"
    assert updated["payload"] == before


@pytest.mark.asyncio
async def test_whatsapp_row_goes_to_email_when_recipient_has_no_opt_in(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.flags["whatsapp_opt_in_required"] = True
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
    }
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-noopt",
        payload={"recipient_id": "user-1"},
    )

    stats = await dispatcher.run_batch()

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
async def test_whatsapp_row_stays_on_whatsapp_once_opted_in(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
        "whatsapp_opt_in_at": "2026-12-07T10:00:00+00:00",
    }
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-opt",
        payload={"recipient_id": "user-1"},
    )

    await dispatcher.run_batch()

    assert [m.channel for m in noop.sent] == ["whatsapp"]


@pytest.mark.asyncio
async def test_opt_in_gate_is_off_by_default_so_existing_profiles_keep_whatsapp(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    # No feature flag row (or flag off): a profile with no recorded opt-in must NOT be
    # silently pushed to SMS. Every existing profile starts with a NULL opt-in.
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
    }
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-flagoff",
        payload={"recipient_id": "user-1"},
    )

    await dispatcher.run_batch()

    assert [m.channel for m in noop.sent] == ["whatsapp"]


@pytest.mark.asyncio
async def test_flag_on_sends_email_only_template_to_email_never_sms(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.flags["whatsapp_opt_in_required"] = True
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"email": True},
    }
    store.user_emails["user-1"] = "vendor@example.com"
    _seed_row(
        store,
        event_type="vendor_onboarding_nudge",
        entity_id="vendor-1",
        template="vendor_onboarding_nudge",
        payload={"recipient_id": "user-1"},
    )

    # Marketing template: pin the clock outside quiet hours (21:00-07:00 Lusaka)
    # so the result does not depend on when CI runs.
    await dispatcher.run_batch(now=datetime(2026, 11, 30, 10, 0, tzinfo=UTC))

    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
async def test_sent_payload_stores_only_original_payload_and_message_id(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    class _WamidAdapter:
        async def send(self, message: Any) -> SendResult:
            return SendResult(success=True, provider_message_id="wamid.PII")

    dispatcher._adapters["whatsapp"] = _WamidAdapter()
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "bem",
        "notif_prefs": {},
        "whatsapp_opt_in_at": "2026-12-07T10:00:00+00:00",
    }
    row = _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-pii",
        payload={"recipient_id": "user-1"},
    )

    await dispatcher.run_batch()

    stored = store.outbox[row["id"]]["payload"]
    assert stored == {"recipient_id": "user-1", "whatsapp_message_id": "wamid.PII"}
    assert "+260970000000" not in str(stored)


@pytest.mark.asyncio
async def test_fallback_row_keeps_only_original_payload_without_injected_contacts(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    class _FailingWhatsApp:
        async def send(self, message: Any) -> SendResult:
            return SendResult(success=False, failure_kind=FailureKind.PERMANENT)

    dispatcher._adapters["whatsapp"] = _FailingWhatsApp()
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "bem",
        "notif_prefs": {},
    }
    row = _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-fb",
        payload={"recipient_id": "user-1"},
    )

    await dispatcher.run_batch()

    assert store.outbox[row["id"]]["status"] == "failed"
    fallbacks = [r for r in store.outbox.values() if r["id"] != row["id"]]
    assert fallbacks, "expected a fallback row"
    for fallback in fallbacks:
        assert "+260970000000" not in str(fallback["payload"])
        assert "phone" not in fallback["payload"]
        assert "to" not in fallback["payload"]


@pytest.mark.asyncio
async def test_two_workers_reading_same_row_send_once(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """Both workers read the row as pending; only the one that wins the claim sends."""
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-race")
    stale = copy.deepcopy(seeded)
    now = datetime.now(UTC)

    first = await dispatcher._process_row(stale, now=now)
    # The second worker read the row before the first claimed it: replay its stale read.
    dispatcher.fetch_row = lambda _row_id: copy.deepcopy(stale)  # type: ignore[method-assign,assignment]
    second = await dispatcher._process_row(stale, now=now)

    assert first == "sent"
    assert second == "skipped"
    assert len(noop.sent) == 1


def test_claim_row_fails_closed_on_error(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-err")

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("db down")

    store.update_outbox = boom  # type: ignore[method-assign]
    assert dispatcher.claim_row(seeded) is False


@pytest.mark.asyncio
async def test_claim_lease_starts_at_claim_time_not_batch_start(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    """A batch older than the lease must not give later rows an already-expired lease."""
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-lease")
    batch_started = datetime.now(UTC) - timedelta(hours=1)

    assert dispatcher.claim_row(copy.deepcopy(seeded)) is True

    lease = datetime.fromisoformat(store.outbox[seeded["id"]]["next_retry_at"])
    assert lease > datetime.now(UTC)
    assert lease > batch_started + timedelta(hours=1)


@pytest.mark.asyncio
async def test_row_with_unrecorded_send_attempt_is_parked_not_resent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """Provider may have accepted before the worker crashed: never a blind resend or fallback."""
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-crash")
    store.outbox[seeded["id"]]["payload"]["_send_started_at"] = "2026-12-19T10:00:00+00:00"

    stats = await dispatcher.run_batch(now=datetime.now(UTC))

    assert noop.sent == []
    assert stats.failed == 1
    row = store.outbox[seeded["id"]]
    assert row["status"] == "failed"
    assert row["payload"]["delivery_unknown"] is True
    assert "_send_started_at" not in row["payload"]
    assert len(store.outbox) == 1  # no fallback row queued


@pytest.mark.asyncio
async def test_uncertain_transport_failure_parks_row_and_never_resends_or_falls_back(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """Provider may have accepted before the response timed out: one send, ever."""
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-timeout")
    attempts = {"n": 0}
    original_send = noop.send

    async def timing_out(message: Any) -> SendResult:
        attempts["n"] += 1
        return SendResult(success=False, failure_kind=FailureKind.UNCERTAIN, message="timeout")

    noop.send = timing_out  # type: ignore[method-assign]
    try:
        stats = await dispatcher.run_batch(now=datetime.now(UTC))
        later = datetime.now(UTC) + timedelta(hours=2)
        await dispatcher.run_batch(now=later)
    finally:
        noop.send = original_send  # type: ignore[method-assign]

    assert attempts["n"] == 1  # no second send, even long after any backoff would have elapsed
    assert stats.failed == 1
    row = store.outbox[seeded["id"]]
    assert row["status"] == "failed"
    assert row["payload"]["delivery_unknown"] is True
    assert "_send_started_at" not in row["payload"]
    assert len(store.outbox) == 1  # no fallback channel queued


@pytest.mark.asyncio
async def test_send_marker_is_cleared_after_a_normal_send(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-clean")

    await dispatcher.run_batch(now=datetime.now(UTC))

    assert len(noop.sent) == 1
    assert "_send_started_at" not in store.outbox[seeded["id"]]["payload"]


@pytest.mark.asyncio
async def test_stale_worker_cannot_complete_a_reassigned_row(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """After the lease expires another worker re-claims; the first worker's writes must miss."""
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-stale")
    row_id = seeded["id"]
    assert dispatcher.claim_row(copy.deepcopy(store.outbox[row_id])) is True

    # Another worker re-claims the row (rotating updated_at) while we still hold the old token.
    store.update_outbox(
        [("eq", "id", row_id)],
        {"next_retry_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat()},
    )

    assert dispatcher.mark_sent(row_id, payload={}, provider_message_id="wamid.1") is False
    assert dispatcher.mark_failed(row_id, attempts=1) is False
    assert dispatcher.schedule_retry(row_id, attempts=1, next_retry_at=datetime.now(UTC)) is False
    assert store.outbox[row_id]["status"] == "pending"


@pytest.mark.asyncio
async def test_no_send_when_claim_ownership_is_lost_before_provider_call(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    seeded = _seed_row(store, event_type="order_confirmed", entity_id="ord-lost")
    row_id = seeded["id"]
    original = dispatcher.mark_send_started

    def lose_ownership(rid: str, **kwargs: Any) -> bool:
        # Someone else re-claimed between our claim and the pre-send marker.
        store.update_outbox([("eq", "id", rid)], {"attempts": 0})
        return original(rid, **kwargs)

    dispatcher.mark_send_started = lose_ownership  # type: ignore[method-assign,assignment]

    outcome = await dispatcher._process_row(copy.deepcopy(seeded), now=datetime.now(UTC))

    assert outcome == "skipped"
    assert noop.sent == []
    assert store.outbox[row_id]["status"] == "pending"


@pytest.mark.asyncio
async def test_fallback_is_enqueued_before_the_row_is_marked_failed(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A crash between the two steps must not lose the fallback."""
    order: list[str] = []
    orig_fallback = dispatcher._enqueue_channel_fallback
    orig_failed = dispatcher.mark_failed

    def fallback(**kwargs: Any) -> bool:
        order.append("fallback")
        return orig_fallback(**kwargs)

    def failed(*args: Any, **kwargs: Any) -> bool:
        order.append("failed")
        return orig_failed(*args, **kwargs)

    dispatcher._enqueue_channel_fallback = fallback  # type: ignore[method-assign]
    dispatcher.mark_failed = failed  # type: ignore[method-assign]
    seeded = _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-order",
        payload={"recipient_id": "user-1"},
    )

    class _FailingWhatsApp:
        async def send(self, message: Any) -> SendResult:
            return SendResult(success=False, failure_kind=FailureKind.PERMANENT)

    dispatcher._adapters["whatsapp"] = _FailingWhatsApp()
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
    }

    await dispatcher._process_row(copy.deepcopy(seeded), now=datetime.now(UTC))

    assert order == ["fallback", "failed"]


# --- Marketing consent fails closed (Codex audit 2a) ---------------------------------------

_OFF_QUIET_HOURS = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)


def _seed_marketing(store: InMemoryOutboxStore, profile: dict[str, Any] | None) -> str:
    if profile is not None:
        prefs = dict(profile.get("notif_prefs") or {})
        # Review requests also need an active topic subscription; these tests are about the
        # channel consent, so subscribe by default (topic tests override the key explicitly).
        prefs.setdefault("review_request", True)
        store.profiles["user-1"] = {
            "id": "user-1",
            "phone": "+260970000000",
            "locale": "en",
            **{**profile, "notif_prefs": prefs},
        }
    row = _seed_row(
        store,
        event_type="review_request",
        entity_id="ord-mkt",
        template="review_request",
        payload={"recipient_id": "user-1"},
    )
    return str(row["id"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "profile",
    [
        {"notif_prefs": {}, "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00"},
        {"notif_prefs": {"whatsapp": None}, "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00"},
        {"notif_prefs": {"whatsapp": "yes"}, "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00"},
        {"notif_prefs": {"whatsapp": True}, "whatsapp_opt_in_at": None},
        {"notif_prefs": {"whatsapp": True}},
    ],
    ids=["no-pref", "null-pref", "malformed-pref", "no-timestamp", "no-timestamp-key"],
)
async def test_marketing_without_explicit_consent_is_not_sent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    profile: dict[str, Any],
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    row_id = _seed_marketing(store, profile)

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_marketing_with_explicit_consent_and_timestamp_is_sent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    _seed_marketing(
        store,
        {"notif_prefs": {"whatsapp": True}, "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00"},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["whatsapp"]


@pytest.mark.asyncio
async def test_marketing_with_unreadable_profile_retries_then_suppresses(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    """A failed/empty profile lookup must never send marketing (fail closed)."""
    row_id = _seed_marketing(store, None)

    first = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)
    assert first.retried == 1
    assert noop.sent == []
    row = store.outbox[row_id]
    assert row["status"] == "pending"
    # Skip the backoff and run out the attempts (max_attempts=3).
    for _attempt in (2, 3):
        row["next_retry_at"] = None
        await dispatcher.run_batch(now=_OFF_QUIET_HOURS)
    assert noop.sent == []
    assert row["status"] == "sent"
    assert row["payload"]["suppression_reason"] == "marketing_consent_unknown"


@pytest.mark.asyncio
async def test_transactional_still_sends_with_no_preferences(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {},
    }
    _seed_row(store, event_type="order_confirmed", entity_id="ord-tx")

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.sent == 1


@pytest.mark.asyncio
async def test_marketing_without_whatsapp_timestamp_falls_back_to_consented_email(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    store.user_emails["user-1"] = "buyer@example.com"
    _seed_marketing(
        store,
        {"notif_prefs": {"whatsapp": True, "email": True}, "whatsapp_opt_in_at": None},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
async def test_marketing_fallback_never_uses_a_channel_without_consent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    store.user_emails["user-1"] = "buyer@example.com"
    row_id = _seed_marketing(
        store,
        {"notif_prefs": {"whatsapp": True, "email": None}, "whatsapp_opt_in_at": None},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_marketing_never_falls_back_to_sms(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    row_id = _seed_marketing(
        store,
        {"notif_prefs": {"whatsapp": True, "sms": True}, "whatsapp_opt_in_at": None},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "topic_value",
    [None, False, "revoked", 0, "true"],
    ids=["null", "false", "revoked-string", "zero", "truthy-string"],
)
async def test_review_request_without_an_active_subscription_is_never_sent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    topic_value: Any,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    row_id = _seed_marketing(
        store,
        {
            "notif_prefs": {"whatsapp": True, "email": True, "review_request": topic_value},
            "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
        },
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "topic_not_subscribed"
    assert len(store.outbox) == 1  # no fallback channel either


@pytest.mark.asyncio
async def test_stop_during_the_pacing_wait_means_zero_provider_calls_and_no_fallback(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    row_id = _seed_marketing(
        store,
        {
            "notif_prefs": {"whatsapp": True, "email": True},
            "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
        },
    )

    async def stop_arrives_while_waiting(channel: str, *, now: Any) -> None:
        # The person texts STOP while the dispatcher sleeps on the channel pace.
        store.profiles["user-1"]["notif_prefs"] = {"whatsapp": False, "sms": False, "email": False}
        store.profiles["user-1"]["whatsapp_opt_in_at"] = None

    monkeypatch.setattr(dispatcher, "_apply_channel_pace", stop_arrives_while_waiting)

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "consent_revoked_before_send"
    assert len(store.outbox) == 1  # no fallback channel either


@pytest.mark.asyncio
async def test_review_request_with_missing_subscription_key_is_never_sent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"whatsapp": True, "email": True},
        "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
    }
    row_id = _seed_marketing(store, None)

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[row_id]["payload"]["suppression_reason"] == "topic_not_subscribed"


@pytest.mark.asyncio
async def test_review_request_with_active_subscription_and_channel_consent_is_sent(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    _seed_marketing(
        store,
        {
            "notif_prefs": {"whatsapp": True, "review_request": True},
            "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00",
        },
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.sent == 1
    assert len(noop.sent) == 1


_OFFERS_ON: dict[str, Any] = {
    "email": True,
    "marketing_email": True,
    "marketing_email_opt_in_at": "2026-12-23T10:00:00+00:00",
}
_OFFERS_TEMPLATES = (
    "birthday_greeting",
    "abandoned_cart_recovery",
    "points_earned",
    "price_drop_alert",
)
_NOT_OFFERS_TEMPLATES = (
    "back_in_stock_alert",
    "saved_search_alert",
    "review_request",
    "vendor_weekly_digest",
    "vendor_onboarding_nudge",
    "stale_listing_alert",
    "kyc_nudge",
)


@pytest.mark.parametrize("template", _OFFERS_TEMPLATES)
def test_offers_emails_need_send_me_offers_not_just_general_email(template: str) -> None:
    from app.services.notifications.dispatcher import marketing_consent_ok

    recipient: dict[str, Any] = {}
    assert marketing_consent_ok("email", recipient, {"email": True}, template) is False
    assert (
        marketing_consent_ok(
            "email", recipient, {"email": True, "marketing_email": "yes"}, template
        )
        is False
    )
    # A bare true without the server-written opt-in time is not evidence of consent.
    assert (
        marketing_consent_ok("email", recipient, {"email": True, "marketing_email": True}, template)
        is False
    )
    for bad_time in (None, "", "   ", 123):
        assert (
            marketing_consent_ok(
                "email",
                recipient,
                {"email": True, "marketing_email": True, "marketing_email_opt_in_at": bad_time},
                template,
            )
            is False
        )
    assert marketing_consent_ok("email", recipient, _OFFERS_ON, template) is True
    # Switching offers on never overrides turning email off.
    assert (
        marketing_consent_ok("email", recipient, {**_OFFERS_ON, "email": False}, template) is False
    )


@pytest.mark.parametrize("template", _NOT_OFFERS_TEMPLATES)
def test_requested_alerts_and_vendor_emails_do_not_need_send_me_offers(template: str) -> None:
    from app.services.notifications.dispatcher import marketing_consent_ok

    assert marketing_consent_ok("email", {}, {"email": True}, template) is True


@pytest.mark.asyncio
async def test_points_earned_email_blocked_until_offers_is_on(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.user_emails["user-1"] = "buyer@example.com"
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"email": True, "whatsapp": False},
    }
    row = _seed_row(
        store,
        event_type="points_earned",
        entity_id="pts-1",
        template="points_earned",
        payload={"recipient_id": "user-1", "points": 10},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[str(row["id"])]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
async def test_points_earned_email_sent_when_offers_on_with_evidence(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.user_emails["user-1"] = "buyer@example.com"
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {**_OFFERS_ON, "whatsapp": False},
    }
    _seed_row(
        store,
        event_type="points_earned",
        entity_id="pts-2",
        template="points_earned",
        payload={"recipient_id": "user-1", "points": 10},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.sent == 1
    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
async def test_points_earned_email_blocked_when_offers_true_has_no_opt_in_time(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
) -> None:
    store.user_emails["user-1"] = "buyer@example.com"
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": {"email": True, "marketing_email": True, "whatsapp": False},
    }
    row = _seed_row(
        store,
        event_type="points_earned",
        entity_id="pts-3",
        template="points_earned",
        payload={"recipient_id": "user-1", "points": 10},
    )

    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)

    assert stats.skipped == 1
    assert noop.sent == []
    assert store.outbox[str(row["id"])]["payload"]["suppression_reason"] == "marketing_opt_out"


@pytest.mark.asyncio
@pytest.mark.parametrize("readable", [True, False])
@pytest.mark.parametrize("prefs", [{}, {"whatsapp": True, "email": False}, {"email": False}])
async def test_without_a_recorded_opt_in_an_order_message_never_uses_whatsapp(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
    prefs: dict[str, Any],
    readable: bool,
) -> None:
    store.flags["whatsapp_opt_in_required"] = True
    store.profiles["user-1"] = {
        "id": "user-1",
        "phone": "+260970000000",
        "locale": "en",
        "notif_prefs": prefs,
    }
    _seed_row(
        store,
        event_type="order_confirmed",
        entity_id="ord-unreadable",
        payload={"recipient_id": "user-1"},
    )
    real = store.table

    def table(name: str) -> Any:
        if name == "feature_flags" and not readable:
            raise ConnectionError("database is away")
        return real(name)

    monkeypatch.setattr(store, "table", table)
    await dispatcher.run_batch()

    assert [m.channel for m in noop.sent] == ["email"]


@pytest.mark.asyncio
async def test_failed_row_records_a_code_never_provider_text(
    store: InMemoryOutboxStore,
    dispatcher: NotificationDispatcher,
) -> None:
    dedupe = build_dedupe_key("kyc_rejected", "kyc-why", "email")
    dispatcher._adapters["email"] = NoopAdapter(
        failures={
            dedupe: SendResult(
                success=False,
                failure_kind=FailureKind.PERMANENT,
                message="Malformed access token EAAGfake; Hi Mary, your code is 123456",
                reason="resend_http_422",
            )
        }
    )
    row = _seed_row(store, event_type="kyc_rejected", entity_id="kyc-why", channel="email")

    stats = await dispatcher.run_batch(now=datetime(2026, 7, 8, 8, 0, tzinfo=UTC))

    assert stats.failed == 1
    updated = store.outbox[row["id"]]
    assert updated["status"] == "failed"
    assert updated["payload"]["failure_reason"] == "resend_http_422"
    assert "EAAGfake" not in str(updated["payload"])
    others = [r for key, r in store.outbox.items() if key != row["id"]]
    assert all("failure_reason" not in r["payload"] for r in others)


@pytest.mark.parametrize("reason", [None, "", "has spaces", "a@b.example", "x" * 81])
def test_failure_reason_refuses_anything_but_a_code(reason: str | None) -> None:
    result = SendResult(success=False, message="secret text", reason=reason)
    assert failure_reason(result) == "unspecified"


@pytest.mark.asyncio
async def test_blocked_vendor_session_never_reaches_provider(
    store: InMemoryOutboxStore,
    noop: NoopAdapter,
    dispatcher: NotificationDispatcher,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WHATSAPP_TOKEN", "t")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123")
    row = _seed_row(
        store,
        event_type="wa_vendor_session",
        entity_id="wamid.test",
        template="wa_session_text",
        payload={
            "to": "+260970000000",
            "kind": "session",
            "vendor_id": "shop",
            "whatsapp_only": True,
            "body": "Shop menu",
        },
    )
    monkeypatch.setattr(dispatcher_module, "session_allowed", lambda *_: False)
    stats = await dispatcher.run_batch(now=_OFF_QUIET_HOURS)
    assert stats.skipped == 1
    assert noop.sent == [] and len(store.outbox) == 1
    assert store.outbox[row["id"]]["payload"]["suppression_reason"] == "vendor_session_blocked"
