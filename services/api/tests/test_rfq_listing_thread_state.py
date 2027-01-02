"""Listing RFQ thread guarded transitions (cart accept path — issue #1366)."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from app.errors import AppError
from app.routers import cart, rfq
from app.services.rfq import listing_thread_state as state
from pydantic import ValidationError

CUSTOMER_A = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B = "22222222-2222-2222-2222-222222222222"
THREAD_ID = "30303030-3030-3030-3030-303030303030"
LISTING_ID = "10101010-1010-1010-1010-101010101010"


class FakeQuery:
    def __init__(self, parent: FakeTable) -> None:
        self._parent = parent
        self._eq: list[tuple[str, Any]] = []
        self._op: str | None = None
        self._payload: dict[str, Any] | None = None

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._eq.append((column, value))
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._op = "update"
        self._payload = payload
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._op = "insert"
        self._payload = payload
        return self

    def _match(self, row: dict[str, Any]) -> bool:
        return all(row.get(column) == value for column, value in self._eq)

    def execute(self) -> MagicMock:
        if self._op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            self._parent._db.rows.setdefault("audit_log", []).append(row)
            return MagicMock(data=[row])
        matched = [row for row in self._parent._db.rows[self._parent._name] if self._match(row)]
        if self._op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict[str, Any]] = []
            for row in matched:
                row.update(self._payload)
                updated.append(dict(row))
            return MagicMock(data=updated)
        return MagicMock(data=matched)


class FakeTable:
    def __init__(self, db: FakeDb, name: str) -> None:
        self._db = db
        self._name = name

    def select(self, *_a: Any, **_k: Any) -> FakeQuery:
        return FakeQuery(self)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        q = FakeQuery(self)
        return q.update(payload)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        q = FakeQuery(self)
        return q.insert(payload)

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self._db.rows[self._name]


class FakeDb:
    def __init__(self, threads: list[dict[str, Any]]) -> None:
        self.rows: dict[str, list[dict[str, Any]]] = {
            "rfq_threads": [dict(t) for t in threads],
            "audit_log": [],
        }

    def table(self, name: str) -> FakeTable:
        return FakeTable(self, name)


def _quoted_thread(*, customer_id: str = CUSTOMER_A, status: str = "quoted") -> dict[str, Any]:
    return {
        "id": THREAD_ID,
        "customer_id": customer_id,
        "listing_id": LISTING_ID,
        "status": status,
        "quote_price_ngwee": 125_000,
    }


def test_accept_quoted_writes_audit_and_updates_status() -> None:
    thread = _quoted_thread()
    db = FakeDb([thread])
    result = state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert result["status"] == "accepted"
    assert db.rows["rfq_threads"][0]["status"] == "accepted"
    audit = db.rows["audit_log"]
    assert len(audit) == 1
    assert audit[0]["action"] == state.AUDIT_ACTION
    assert audit[0]["before"] == {"status": "quoted"}
    assert audit[0]["after"]["status"] == "accepted"


def test_wrong_owner_rejected() -> None:
    thread = _quoted_thread(customer_id=CUSTOMER_A)
    db = FakeDb([thread])
    with pytest.raises(AppError) as exc:
        state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_B)
    assert exc.value.http_status == 403
    assert exc.value.code == "rfq.forbidden"
    assert db.rows["audit_log"] == []


def test_invalid_transition_from_pending() -> None:
    thread = _quoted_thread(status="pending")
    db = FakeDb([thread])
    with pytest.raises(AppError) as exc:
        state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert exc.value.http_status == 409
    assert exc.value.code == "rfq.invalid_transition"


def test_concurrent_status_change_returns_conflict() -> None:
    """Second writer loses the optimistic lock on ``status``."""
    thread = _quoted_thread()
    db = FakeDb([thread])
    db.rows["rfq_threads"][0]["status"] = "rejected"

    with pytest.raises(AppError) as exc:
        state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert exc.value.http_status == 409
    assert exc.value.code == "rfq.status_conflict"


def test_idempotent_when_already_accepted() -> None:
    thread = _quoted_thread(status="accepted")
    db = FakeDb([thread])
    result = state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert result["status"] == "accepted"
    assert db.rows["audit_log"] == []


def test_release_accept_restores_quoted_and_audits() -> None:
    db = FakeDb([_quoted_thread(status="accepted")])
    state.release_accept(db, thread_id=THREAD_ID, customer_id=CUSTOMER_A)
    assert db.rows["rfq_threads"][0]["status"] == "quoted"
    assert db.rows["audit_log"][0]["after"]["reason"] == "cart_write_failed"


def test_release_accept_leaves_a_rejected_thread_alone() -> None:
    db = FakeDb([_quoted_thread(status="rejected")])
    state.release_accept(db, thread_id=THREAD_ID, customer_id=CUSTOMER_A)
    assert db.rows["rfq_threads"][0]["status"] == "rejected"
    assert db.rows["audit_log"] == []


def _call_accept(
    monkeypatch: pytest.MonkeyPatch, db: FakeDb, cart_db: MagicMock, expected: int | None = None
) -> None:
    """Run the accept route with everything around the RFQ claim stubbed out."""
    seen = dict(db.rows["rfq_threads"][0], status="quoted")
    monkeypatch.setattr(cart, "service_db_client", lambda: _Both(db, cart_db))
    monkeypatch.setattr(rfq, "load_rfq_for_cart_accept", lambda *_a, **_k: seen)
    for name in ("_business_eligible_for_user", "fetch_listing", "_enforce_listing_cart_rules"):
        monkeypatch.setattr(cart, name, lambda *_a, **_k: None)
    monkeypatch.setattr(cart, "_resolve_line_location_id", lambda *_a, **_k: None)
    monkeypatch.setattr(cart, "_extract_bearer_token", lambda _r: None)
    monkeypatch.setattr(cart, "_db_client_for_owner", lambda *_a, **_k: cart_db)
    cart.accept_rfq_into_cart(
        THREAD_ID,
        cart.AcceptRfqCartRequest(qty=1, expected_price_ngwee=expected),
        cart.CartOwner(cart_id="c1", user_id=CUSTOMER_A, guest_token=None, is_guest=False),
        MagicMock(),
        MagicMock(),
    )


class _Both:
    def __init__(self, db: FakeDb, cart_db: MagicMock) -> None:
        self._db, self._cart_db = db, cart_db

    def table(self, name: str) -> Any:
        return self._cart_db.table(name) if name == "cart_items" else self._db.table(name)


def test_accept_route_writes_no_cart_line_when_the_claim_is_lost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, cart_db = FakeDb([_quoted_thread(status="rejected")]), MagicMock()
    with pytest.raises(AppError) as exc:
        _call_accept(monkeypatch, db, cart_db)
    assert exc.value.code == "rfq.status_conflict"
    cart_db.table.assert_not_called()


@pytest.mark.parametrize("expected", [None, 125_000])
def test_accept_route_adds_the_line_at_the_price_on_screen(
    monkeypatch: pytest.MonkeyPatch, expected: int | None
) -> None:
    db, cart_db = FakeDb([_quoted_thread()]), MagicMock()
    cart_db.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = []  # noqa: E501
    monkeypatch.setattr(cart, "_fetch_cart_items", lambda *_a: [])
    monkeypatch.setattr(cart, "fetch_listings_for_items", lambda _i: {})
    monkeypatch.setattr(cart, "_cart_response", lambda **_k: None)
    _call_accept(monkeypatch, db, cart_db, expected)
    line = cart_db.table.return_value.insert.call_args.args[0]
    assert line["unit_price_ngwee"] == 125_000
    assert db.rows["rfq_threads"][0]["status"] == "accepted"


@pytest.mark.parametrize("expected", [124_999, 125_001])
def test_accept_route_refuses_another_price_and_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, expected: int
) -> None:
    db, cart_db = FakeDb([_quoted_thread()]), MagicMock()
    with pytest.raises(AppError) as exc:
        _call_accept(monkeypatch, db, cart_db, expected)
    assert (exc.value.code, exc.value.http_status) == ("rfq.price_changed", 409)
    assert db.rows["rfq_threads"][0]["status"] == "quoted"
    assert db.rows["audit_log"] == []
    cart_db.table.assert_not_called()


@pytest.mark.parametrize("value", [0, -1, 1250.0, "125000"])
def test_the_price_on_screen_is_whole_ngwee(value: Any) -> None:
    with pytest.raises(ValidationError):
        cart.AcceptRfqCartRequest(expected_price_ngwee=value)


def test_accept_route_releases_the_quote_when_the_cart_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, cart_db = FakeDb([_quoted_thread()]), MagicMock()
    cart_db.table.side_effect = RuntimeError("cart down")
    with pytest.raises(RuntimeError):
        _call_accept(monkeypatch, db, cart_db)
    assert db.rows["rfq_threads"][0]["status"] == "quoted"


def test_a_requote_between_read_and_accept_is_a_conflict() -> None:
    """The status is still "quoted", so only the price tells the two quotes apart."""
    thread = _quoted_thread()
    db = FakeDb([thread])
    db.rows["rfq_threads"][0]["quote_price_ngwee"] = 150_000

    with pytest.raises(AppError) as exc:
        state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert exc.value.code == "rfq.status_conflict"
    assert db.rows["rfq_threads"][0]["status"] == "quoted"
    assert db.rows["audit_log"] == []


def test_a_failed_audit_write_leaves_the_status_unchanged() -> None:
    class NoAudit(FakeDb):
        def table(self, name: str) -> Any:
            if name == "audit_log":
                raise RuntimeError("audit down")
            return super().table(name)

    thread = _quoted_thread()
    db = NoAudit([thread])
    with pytest.raises(RuntimeError):
        state.accept_quoted_for_customer(db, thread=thread, customer_id=CUSTOMER_A)
    assert db.rows["rfq_threads"][0]["status"] == "quoted"
