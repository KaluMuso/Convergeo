"""Failure paths of the vendor WhatsApp safeguards. No database needed."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.logging import JsonFormatter
from app.main import create_app
from app.routers import vendor_orders
from app.services.whatsapp import bindings, confirm, guard, inbound
from app.services.whatsapp.dedupe_key import dedupe_log_fields, session_reply_entity_id
from app.services.whatsapp.phones import e164
from fastapi.testclient import TestClient
from tests.confirmed_phone_fixtures import ConfirmedPhones
from tests.test_csv_import import (
    _apply_supabase_overrides,
    _auth_headers,
    _mock_auth,
    _mock_supabase,
)

PHONE = "+260970000001"
SENDER = "260970000001"
VENDOR = str(uuid.uuid4())
OTHER_VENDOR = str(uuid.uuid4())
OWNER = str(uuid.uuid4())
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


class _Query:
    def __init__(self, db: FakeDb, table: str) -> None:
        self.db, self.table = db, table
        self.filters: list[Any] = []
        self.op = "select"
        self.payload: dict[str, Any] = {}

    def select(self, *_: Any, **__: Any) -> _Query:
        return self

    def limit(self, *_: Any) -> _Query:
        return self

    def insert(self, payload: dict[str, Any]) -> _Query:
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload: dict[str, Any]) -> _Query:
        self.op, self.payload = "update", payload
        return self

    def delete(self) -> _Query:
        self.op = "delete"
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self.filters.append(lambda row: str(row.get(column)) == str(value))
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self.filters.append(lambda row: row.get(column) is None)
        return self

    def gt(self, column: str, value: str) -> _Query:
        self.filters.append(
            lambda row: row.get(column) is not None and str(row.get(column)) > value
        )
        return self

    def execute(self) -> SimpleNamespace:
        table = self.db.tables.setdefault(self.table, [])
        if self.op == "insert":
            row = {"id": str(uuid.uuid4()), "revoked_at": None, "consumed_at": None}
            row.update(self.payload)
            table.append(row)
            return SimpleNamespace(data=[dict(row)])
        found = [row for row in table if all(check(row) for check in self.filters)]
        if self.op == "update":
            for row in found:
                row.update(self.payload)
        if self.op == "delete":
            self.db.tables[self.table] = [row for row in table if row not in found]
        return SimpleNamespace(data=[dict(row) for row in found])


class FakeDb:
    def __init__(self) -> None:
        self.hits: dict[str, int] = {}
        self.tables: dict[str, list[dict[str, Any]]] = {
            "vendors": [
                {"id": VENDOR, "owner_user_id": OWNER, "status": "active", "kyc_tier": 1},
                {"id": OTHER_VENDOR, "owner_user_id": "x", "status": "active", "kyc_tier": 1},
            ],
            "profiles": [{"id": OWNER, "phone": PHONE}],
            "whatsapp_vendor_numbers": [],
            "whatsapp_pending_actions": [],
            "audit_log": [],
        }
        self.auth = ConfirmedPhones(self.tables)

    def table(self, name: str) -> _Query:
        return _Query(self, name)

    def rpc(self, _name: str, params: dict[str, Any]) -> Any:
        key = f"{params['p_scope']}:{params['p_key']}"
        self.hits[key] = self.hits.get(key, 0) + 1
        row = {"allowed": self.hits[key] <= params["p_limit"], "retry_after_seconds": 0}
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=[row]))


def _bound() -> FakeDb:
    db = FakeDb()
    bindings.bind_number(db, vendor_id=VENDOR, phone=PHONE, admin_id="admin")
    return db


def _message(age: timedelta = timedelta()) -> dict[str, Any]:
    return {"id": "wamid.1", "timestamp": str(int((NOW - age).timestamp()))}


def _admit(db: Any, message: dict[str, Any]) -> dict[str, str] | None:
    return guard.admit_vendor_message(db, phone=SENDER, message=message, now=NOW)


# --- bound numbers ----------------------------------------------------------


def test_bound_owner_is_admitted() -> None:
    assert _admit(_bound(), _message()) == {"vendor_id": VENDOR, "owner_user_id": OWNER}


def test_unbound_owner_is_refused() -> None:
    assert _admit(FakeDb(), _message()) is None


def test_changed_phone_is_refused_even_if_the_binding_is_still_live() -> None:
    db = _bound()
    db.tables["profiles"][0]["phone"] = "+260761359005"
    assert _admit(db, _message()) is None


@pytest.mark.parametrize(
    "auth_user",
    [
        {"id": OWNER, "phone": PHONE, "phone_confirmed_at": None},
        {"id": OWNER, "phone": "+260761359005"},
    ],
)
def test_number_typed_on_the_profile_but_not_confirmed_is_refused(
    auth_user: dict[str, Any],
) -> None:
    db = _bound()
    assert _admit(db, _message()) is not None
    db.tables["auth_users"] = [auth_user]
    assert _admit(db, _message()) is None

    fresh = FakeDb()
    fresh.tables["auth_users"] = [auth_user]
    with pytest.raises(AppError):
        bindings.bind_number(fresh, vendor_id=VENDOR, phone=PHONE, admin_id="admin")


def test_suspended_or_unverified_shop_is_refused() -> None:
    for change in ({"status": "suspended"}, {"kyc_tier": 0}):
        db = _bound()
        db.tables["vendors"][0].update(change)
        assert _admit(db, _message()) is None


def test_removed_binding_is_refused() -> None:
    db = _bound()
    assert bindings.revoke_number(db, VENDOR, reason="admin_removed") == 1
    assert _admit(db, _message()) is None


# --- stale and rate ---------------------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        _message(timedelta(minutes=10, seconds=1)),
        _message(-timedelta(minutes=6)),
        {"id": "wamid.1"},
        {"id": "wamid.1", "timestamp": "soon"},
    ],
)
def test_stale_or_untimed_message_is_refused_without_counting(message: dict[str, Any]) -> None:
    db = _bound()
    assert _admit(db, message) is None
    assert db.hits == {}


def test_message_just_inside_ten_minutes_is_admitted() -> None:
    assert _admit(_bound(), _message(timedelta(minutes=9, seconds=59))) is not None


def test_sender_over_the_limit_is_refused() -> None:
    db = _bound()
    for _ in range(guard.RATE_LIMIT):
        assert _admit(db, _message()) is not None
    assert _admit(db, _message()) is None


def test_broken_rate_counter_fails_closed() -> None:
    db = _bound()

    def boom(*_: Any) -> Any:
        raise RuntimeError("down")

    db.rpc = boom  # type: ignore[assignment,method-assign]
    assert _admit(db, _message()) is None


# --- confirm step -----------------------------------------------------------


def _create(db: FakeDb, message_id: str | None = "wamid.1", now: datetime = NOW) -> str | None:
    return confirm.create_pending(
        db,
        vendor_id=VENDOR,
        phone=SENDER,
        action="stock",
        params={"qty": 2},
        inbound_message_id=message_id,
        now=now,
    )


def _take(db: FakeDb, code: str, now: datetime = NOW, vendor: str = VENDOR) -> Any:
    return confirm.take_pending(db, vendor_id=vendor, phone=SENDER, code=code, now=now)


@pytest.mark.parametrize("text", ["yes", "YES 12", "yes 12345", "accept 4821", ""])
def test_only_yes_with_four_digits_confirms(text: str) -> None:
    assert confirm.parse_confirmation(text) is None


def test_code_works_once() -> None:
    db = FakeDb()
    code = _create(db)
    assert code is not None and confirm.parse_confirmation(f" Yes {code} ") == code
    assert _take(db, code)["params"] == {"qty": 2}
    assert _take(db, code) is None


def test_wrong_code_wrong_shop_and_expired_code_do_nothing() -> None:
    db = FakeDb()
    code = _create(db)
    assert code is not None
    wrong = f"{(int(code) + 1) % 10_000:04d}"
    assert _take(db, wrong) is None
    assert _take(db, code, vendor=OTHER_VENDOR) is None
    assert _take(db, code, now=NOW + confirm.CONFIRM_TTL) is None


def test_repeated_delivery_creates_nothing_and_a_new_request_replaces_the_old() -> None:
    db = FakeDb()
    first = _create(db)
    assert _create(db) is None
    second = _create(db, "wamid.2")
    assert first is not None and second is not None
    live = [r for r in db.tables["whatsapp_pending_actions"] if r["consumed_at"] is None]
    assert [r["source_message_id"] for r in live] == ["wamid.2"]


def test_a_used_code_is_told_apart_from_a_wrong_or_replaced_one() -> None:
    db = FakeDb()
    first = _create(db)
    assert first is not None
    used = {"vendor_id": VENDOR, "phone": SENDER}
    assert confirm.find_used(db, code=first, now=NOW, **used) is None  # still live
    pending = _take(db, first)
    assert pending is not None
    confirm.record_result(db, pending=pending, result="Done.")
    found = confirm.find_used(db, code=first, now=NOW + timedelta(minutes=9), **used)
    assert found is not None and found["params"] == {"qty": 2, "result": "Done."}
    late = NOW + confirm.USED_MEMORY
    assert confirm.find_used(db, code=first, now=late, **used) is None

    replaced = FakeDb()
    old = _create(replaced)
    new = _create(replaced, "wamid.2")
    assert old is not None and new is not None
    if old != new:
        assert confirm.find_used(replaced, code=old, now=NOW, **used) is None


def test_no_message_id_means_no_pending_action() -> None:
    assert _create(FakeDb(), None) is None


def test_removing_the_number_drops_unconfirmed_actions() -> None:
    db = _bound()
    code = _create(db)
    assert code is not None
    bindings.revoke_number(db, VENDOR, reason="admin_removed")
    assert _take(db, code) is None


@pytest.mark.parametrize("sender", ["", "US.13491208655", "kaluba", "ZM.260970000001"])
def test_a_sender_without_a_phone_number_is_refused_without_counting(sender: str) -> None:
    db = _bound()
    assert guard.admit_vendor_message(db, phone=sender, message=_message(), now=NOW) is None
    assert db.hits == {}


@pytest.mark.parametrize("typed", ["+260 970 000-001", "(260) 970000001", SENDER, PHONE])
def test_numbers_typed_with_spacing_or_a_plus_still_work(typed: str) -> None:
    assert e164(typed) == PHONE


def test_the_adapter_log_fields_never_hold_the_message_id() -> None:
    fields = dedupe_log_fields("wa_vendor_session:wamid.HBgMMjYwOTcxNzE1MjcwABC123:whatsapp")
    assert fields["dedupe_event_type"] == "wa_vendor_session"
    assert "ABC123" not in str(fields)


def test_a_failed_pending_insert_logs_no_row_values(caplog: pytest.LogCaptureFixture) -> None:
    class _Broken(FakeDb):
        def table(self, name: str) -> _Query:
            query = super().table(name)

            def _insert(_payload: dict[str, Any]) -> _Query:
                raise RuntimeError(f"Key (phone)=({PHONE}) already exists")

            query.insert = _insert  # type: ignore[assignment,method-assign]
            return query

    assert _create(_Broken()) is None
    assert "pending_action_insert_failed" in caplog.text
    assert SENDER not in caplog.text


@pytest.mark.parametrize("source", ["inbound", "pickup"])
def test_outer_error_logs_keep_row_values_out_of_the_printed_line(
    source: str, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fail(*_: Any, **__: Any) -> Any:
        raise RuntimeError(f"Failing row contains ({PHONE}, wamid.PRIVATE, hello)")

    if source == "inbound":
        monkeypatch.setattr(inbound, "flag_enabled", lambda *_: True)
        monkeypatch.setattr(inbound, "admit_vendor_message", lambda *_, **__: {"vendor_id": VENDOR})
        monkeypatch.setattr(inbound, "handle_confirmation", _fail)
        message = {"id": "wamid.PRIVATE", "text": {"body": "hello"}}
        assert inbound.handle_vendor_whatsapp(object(), phone=SENDER, message=message) is False
    else:
        monkeypatch.setattr(vendor_orders, "issue_pickup_tokens", _fail)
        vendor_orders._announce_ready_for_pickup(
            object(),  # type: ignore[arg-type]
            order_row={"id": "order-1", "fulfilment": "pickup"},
        )
    [record] = [r for r in caplog.records if r.levelname == "WARNING"]
    printed = JsonFormatter().format(record)
    assert SENDER not in printed
    assert "PRIVATE" not in printed
    assert record.error_type == "RuntimeError"  # type: ignore[attr-defined]


# --- reply dedupe -----------------------------------------------------------


def test_reply_id_follows_the_inbound_message_and_never_holds_the_phone() -> None:
    assert session_reply_entity_id("wamid.9") == "wamid.9"
    first, second = session_reply_entity_id(None), session_reply_entity_id(None)
    assert first != second
    assert SENDER not in first


# --- admin route ------------------------------------------------------------

URL = f"/admin/vendors/{VENDOR}/whatsapp-number"


def _client(
    monkeypatch: pytest.MonkeyPatch, db: FakeDb, roles: frozenset[str]
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch)
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda user_id, service_client: roles)
    wrapper = _mock_supabase(monkeypatch, db)  # type: ignore[arg-type]
    monkeypatch.setattr("app.core.admin_audit.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    _apply_supabase_overrides(app, wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def db() -> FakeDb:
    return FakeDb()


@pytest.fixture
def admin(monkeypatch: pytest.MonkeyPatch, db: FakeDb) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, db, frozenset({"admin"}))


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch, db: FakeDb) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, db, frozenset({"vendor"}))


def test_vendor_cannot_bind_or_remove_a_number(vendor: TestClient, db: FakeDb) -> None:
    put = vendor.put(URL, headers=_auth_headers(), json={"phone": PHONE})
    assert put.status_code in (401, 403)
    assert vendor.delete(URL, headers=_auth_headers()).status_code in (401, 403)
    assert db.tables["whatsapp_vendor_numbers"] == []


def test_admin_binds_reads_and_removes_with_masked_audit(admin: TestClient, db: FakeDb) -> None:
    put = admin.put(URL, headers=_auth_headers(), json={"phone": PHONE})
    assert put.status_code == 200, put.text
    assert put.json()["phone_last4"] == "0001"
    assert admin.get(URL, headers=_auth_headers()).json()["bound"] is True
    assert admin.delete(URL, headers=_auth_headers()).json()["bound"] is False
    assert admin.delete(URL, headers=_auth_headers()).status_code == 404
    assert len(db.tables["audit_log"]) == 2
    assert SENDER not in str(db.tables["audit_log"])


def test_admin_cannot_bind_a_number_that_is_not_the_owners(admin: TestClient, db: FakeDb) -> None:
    response = admin.put(URL, headers=_auth_headers(), json={"phone": "+260761359005"})
    assert response.status_code == 422
    assert db.tables["whatsapp_vendor_numbers"] == []


def test_admin_cannot_bind_a_number_another_shop_holds(admin: TestClient, db: FakeDb) -> None:
    db.tables["whatsapp_vendor_numbers"].append(
        {"vendor_id": OTHER_VENDOR, "phone": PHONE, "revoked_at": None}
    )
    assert admin.put(URL, headers=_auth_headers(), json={"phone": PHONE}).status_code == 409


@pytest.fixture
def moderator(monkeypatch: pytest.MonkeyPatch, db: FakeDb) -> Generator[TestClient, None, None]:
    yield from _client(monkeypatch, db, frozenset({"moderator"}))


def test_moderator_cannot_read_bind_or_remove_a_number(moderator: TestClient, db: FakeDb) -> None:
    put = moderator.put(URL, headers=_auth_headers(), json={"phone": PHONE})
    assert put.status_code == 403
    assert moderator.get(URL, headers=_auth_headers()).status_code == 403
    assert moderator.delete(URL, headers=_auth_headers()).status_code == 403
    assert db.tables["whatsapp_vendor_numbers"] == []


@pytest.mark.parametrize("method", ["put", "delete"])
def test_binding_routes_are_rate_limited_at_runtime(
    admin: TestClient, db: FakeDb, monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    keys: list[str] = []

    def _bump(**kwargs: Any) -> tuple[bool, int]:
        keys.append(kwargs["key"])
        return False, 60

    monkeypatch.setattr("app.core.ratelimit_policies.bump_rate_counter", _bump)
    body = {"json": {"phone": PHONE}} if method == "put" else {}
    response = admin.request(method.upper(), URL, headers=_auth_headers(), **body)
    assert response.status_code == 429, response.text
    assert keys[0].startswith(f"{method.upper()} /vendors/{{vendor_id}}/whatsapp-number|")
    assert db.tables["whatsapp_vendor_numbers"] == []
