"""Lane C-T2 / B2 A2: disputes HTTP authz — cross-customer and cross-vendor isolation.

Postgres-free: fake Supabase client + dependency overrides exercise the disputes
router end-to-end (open + read). Expect 403/404 with no dispute row created on
open and no dispute payload leaked on read.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient

CUSTOMER_A_ID = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
VENDOR_OWNER_A = "33333333-3333-3333-3333-333333333333"
VENDOR_OWNER_B = "44444444-4444-4444-4444-444444444444"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
DISPUTE_A_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
EVIDENCE_PATH_A = f"orders/{CUSTOMER_A_ID}/{ORDER_A_ID}/evidence-1.jpg"
EVIDENCE_PATH_B = f"orders/{CUSTOMER_B_ID}/{ORDER_A_ID}/evidence-1.jpg"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = list(filters)
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._in_filter: tuple[str, list[Any]] | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = (columns, count)
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._in_filter = (column, values)
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def maybe_single(self) -> FakeQuery:
        self._maybe_single = True
        return self

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "update"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = str(uuid4())
            if "created_at" not in row:
                row["created_at"] = "2026-12-11T00:00:00+00:00"
            if "updated_at" not in row:
                row["updated_at"] = "2026-12-11T00:00:00+00:00"
            if "evidence_paths" not in row:
                row["evidence_paths"] = []
            self._parent.rows.append(row)
            return MagicMock(data=[row], count=None)

        rows = self._filtered_rows()
        if self._pending_op == "update":
            assert isinstance(self._payload, dict)
            for row in rows:
                row.update(self._payload)

        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
        if self._in_filter is not None:
            column, values = self._in_filter
            allowed = set(values)
            rows = [row for row in rows if row.get(column) in allowed]
        return rows


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "orders": FakeTable(),
            "disputes": FakeTable(),
            "vendors": FakeTable(),
            "audit_log": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables.setdefault(name, FakeTable())

    def rpc(self, *_args: Any, **_kwargs: Any) -> MagicMock:
        payload = MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}])
        return MagicMock(execute=MagicMock(return_value=payload))


class _FakeServiceWrapper:
    def __init__(self, client: FakeSupabaseClient) -> None:
        self.client = client


_APP: list[FastAPI] = []


def _shared_app() -> FastAPI:
    if not _APP:
        _APP.append(create_app())
    return _APP[0]


def _make_client(
    *,
    user_id: str,
    roles: frozenset[str],
    fake: FakeSupabaseClient,
) -> TestClient:
    app = _shared_app()
    app.dependency_overrides.clear()

    async def override_current_user() -> CurrentUser:
        return CurrentUser(id=user_id, roles=roles, token="test-token")

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_supabase_client] = lambda: _FakeServiceWrapper(fake)
    return TestClient(app, raise_server_exceptions=False)


def _seed_order_and_dispute(
    fake: FakeSupabaseClient,
    *,
    include_dispute: bool = True,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_A_ID,
            "customer_id": CUSTOMER_A_ID,
            "vendor_id": VENDOR_A_ID,
            "status": "delivered",
        }
    )
    fake.tables["vendors"].rows.append(
        {"id": VENDOR_A_ID, "owner_user_id": VENDOR_OWNER_A},
    )
    fake.tables["vendors"].rows.append(
        {"id": VENDOR_B_ID, "owner_user_id": VENDOR_OWNER_B},
    )
    if include_dispute:
        fake.tables["disputes"].rows.append(
            {
                "id": DISPUTE_A_ID,
                "order_id": ORDER_A_ID,
                "opener_user_id": CUSTOMER_A_ID,
                "status": "open",
                "evidence_paths": [EVIDENCE_PATH_A],
                "vendor_response": None,
                "admin_decision": None,
                "created_at": "2026-12-11T00:00:00+00:00",
                "updated_at": "2026-12-11T00:00:00+00:00",
            }
        )


def _assert_access_denied(response: Any, *, dispute_id: str, order_id: str) -> None:
    assert response.status_code in (403, 404)
    text = response.text
    assert dispute_id not in text
    assert order_id not in text or response.status_code == 404


@pytest.fixture(autouse=True)
def _no_dispute_notifications(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.notifications.lifecycle.notify_dispute_opened",
        lambda *_a, **_k: None,
    )


def test_customer_owner_can_open_and_read_dispute() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake, include_dispute=False)
    client = _make_client(
        user_id=CUSTOMER_A_ID,
        roles=frozenset({"customer"}),
        fake=fake,
    )

    opened = client.post(
        f"/disputes/orders/{ORDER_A_ID}",
        json={"evidence_paths": [EVIDENCE_PATH_A], "description": "Item missing"},
    )
    assert opened.status_code == 200
    payload = opened.json()
    assert payload["order_id"] == ORDER_A_ID
    assert payload["created"] is True
    assert len(fake.tables["disputes"].rows) == 1

    dispute_id = str(payload["dispute_id"])
    by_id = client.get(f"/disputes/{dispute_id}")
    assert by_id.status_code == 200
    assert by_id.json()["id"] == dispute_id

    by_order = client.get(f"/disputes/orders/{ORDER_A_ID}")
    assert by_order.status_code == 200
    assert by_order.json()["order_id"] == ORDER_A_ID


def test_order_vendor_can_read_dispute() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=VENDOR_OWNER_A,
        roles=frozenset({"vendor"}),
        fake=fake,
    )

    response = client.get(f"/disputes/{DISPUTE_A_ID}")
    assert response.status_code == 200
    assert response.json()["id"] == DISPUTE_A_ID


def test_cross_customer_open_dispute_rejected_without_row() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake, include_dispute=False)
    client = _make_client(
        user_id=CUSTOMER_B_ID,
        roles=frozenset({"customer"}),
        fake=fake,
    )

    response = client.post(
        f"/disputes/orders/{ORDER_A_ID}",
        json={"evidence_paths": [EVIDENCE_PATH_B], "description": "Not my order"},
    )

    assert response.status_code in (403, 404)
    assert fake.tables["disputes"].rows == []


def test_cross_customer_read_by_dispute_id_denied() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=CUSTOMER_B_ID,
        roles=frozenset({"customer"}),
        fake=fake,
    )

    response = client.get(f"/disputes/{DISPUTE_A_ID}")
    _assert_access_denied(response, dispute_id=DISPUTE_A_ID, order_id=ORDER_A_ID)


def test_cross_customer_read_by_order_id_denied() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=CUSTOMER_B_ID,
        roles=frozenset({"customer"}),
        fake=fake,
    )

    response = client.get(f"/disputes/orders/{ORDER_A_ID}")
    _assert_access_denied(response, dispute_id=DISPUTE_A_ID, order_id=ORDER_A_ID)


def test_other_vendor_read_by_dispute_id_denied() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=VENDOR_OWNER_B,
        roles=frozenset({"vendor"}),
        fake=fake,
    )

    response = client.get(f"/disputes/{DISPUTE_A_ID}")
    _assert_access_denied(response, dispute_id=DISPUTE_A_ID, order_id=ORDER_A_ID)


def test_other_vendor_read_by_order_id_denied() -> None:
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=VENDOR_OWNER_B,
        roles=frozenset({"vendor"}),
        fake=fake,
    )

    response = client.get(f"/disputes/orders/{ORDER_A_ID}")
    _assert_access_denied(response, dispute_id=DISPUTE_A_ID, order_id=ORDER_A_ID)


def test_customer_cannot_open_dispute_when_one_already_exists_for_order() -> None:
    """Idempotent open by the lawful customer must not mint a second dispute row."""
    fake = FakeSupabaseClient()
    _seed_order_and_dispute(fake)
    client = _make_client(
        user_id=CUSTOMER_A_ID,
        roles=frozenset({"customer"}),
        fake=fake,
    )

    response = client.post(
        f"/disputes/orders/{ORDER_A_ID}",
        json={"evidence_paths": [EVIDENCE_PATH_A], "description": "Again"},
    )
    assert response.status_code == 200
    assert response.json()["created"] is False
    assert len(fake.tables["disputes"].rows) == 1
    assert fake.tables["disputes"].rows[0]["id"] == DISPUTE_A_ID