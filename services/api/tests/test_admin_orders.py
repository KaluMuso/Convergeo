from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.errors import AppError
from app.main import create_app
from app.routers.admin_orders import (
    MANUAL_ESCROW_CONFIRMATION_PHRASE,
    enforce_dual_note,
    post_manual_escrow_transaction,
)
from app.services.escrow.release_accounting import ReleaseAccountingError
from app.services.orders.admin_lists import load_order_totals
from app.services.orders.state import OrderEvent
from fastapi.testclient import TestClient

USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"
ADMIN_ID = "66666666-6666-6666-6666-666666666666"
VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
CUSTOMER_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ORDER_ID = "30303030-3030-3030-3030-303030303030"
ORDER_B_ID = "31313131-3131-3131-3131-313131313131"
CHECKOUT_GROUP_ID = "40404040-4040-4040-4040-404040404040"
ESCROW_ACCOUNT_ID = "50505050-5050-5050-5050-505050505050"
CASH_ACCOUNT_ID = "60606060-6060-6060-6060-606060606060"
VALID_TOKEN = "valid.jwt.token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._start = 0
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._selected_columns = "*"
        self._or_filter: str | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        self._selected_columns = columns
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def ilike(self, column: str, pattern: str) -> FakeQuery:
        self._filters.append(("ilike", column, pattern))
        return self

    def is_(self, column: str, value: str) -> FakeQuery:
        self._filters.append(("is", column, value))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("lt", column, value))
        return self

    def or_(self, expression: str) -> FakeQuery:
        self._or_filter = expression
        return self

    def gte(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("gte", column, value))
        return self

    def lte(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("lte", column, value))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._order = (column, desc)
        return self

    def limit(self, count: int) -> FakeQuery:
        self._limit = count
        return self

    def range(self, start: int, end: int) -> FakeQuery:
        self._start, self._limit = start, end - start + 1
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
                row["id"] = f"{len(self._parent.rows):08x}-fake-fake-fake-fakefakefake"
            if "created_at" not in row:
                row["created_at"] = datetime.now(UTC).isoformat()
            self._parent.rows.append(row)
            return MagicMock(data=[row])

        if self._pending_op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict[str, Any]] = []
            for row in self._parent.rows:
                if all(
                    row.get(column) == value for op, column, value in self._filters if op == "eq"
                ):
                    row.update(self._payload)
                    updated.append(dict(row))
            return MagicMock(data=updated)

        rows = self._apply_filters(self._parent.rows)
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[self._start : self._start + self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)

    def _apply_filters(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        filtered = rows
        if self._or_filter:
            filtered = [row for row in filtered if self._matches_or(row, self._or_filter)]
        for op, column, value in self._filters:
            if op == "eq":
                filtered = [row for row in filtered if row.get(column) == value]
            elif op == "in":
                allowed = set(value)
                filtered = [row for row in filtered if row.get(column) in allowed]
            elif op == "ilike":
                needle = value.strip("%").lower()
                filtered = [row for row in filtered if needle in str(row.get(column, "")).lower()]
            elif op == "gte":
                filtered = [row for row in filtered if str(row.get(column)) >= value]
            elif op == "lte":
                filtered = [row for row in filtered if str(row.get(column)) <= value]
            elif op == "is" and value == "null":
                filtered = [row for row in filtered if row.get(column) is None]
            elif op == "lt":
                filtered = [
                    row
                    for row in filtered
                    if datetime.fromisoformat(str(row.get(column)))
                    < datetime.fromisoformat(str(value))
                ]
        return filtered

    def _matches_or(self, row: dict[str, Any], expression: str) -> bool:
        clauses = expression.split(",")
        for clause in clauses:
            if ".ilike." not in clause:
                continue
            column, pattern = clause.split(".ilike.", 1)
            needle = pattern.strip("%").lower()
            if needle in str(row.get(column, "")).lower():
                return True
        return False


class FakeTable:
    def __init__(self, *, absent_columns: frozenset[str] = frozenset()) -> None:
        self.rows: list[dict[str, Any]] = []
        # Columns the real table does not have: asking for one is an error, as on Postgres.
        self.absent_columns = absent_columns

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        asked = {name.strip() for name in columns.split(",")}
        assert not asked & self.absent_columns, f"no such column: {asked & self.absent_columns}"
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "orders": FakeTable(absent_columns=frozenset({"total_ngwee"})),
            "profiles": FakeTable(),
            "vendors": FakeTable(),
            "order_items": FakeTable(),
            "payments": FakeTable(),
            "ledger_transactions": FakeTable(),
            "ledger_postings": FakeTable(),
            "ledger_accounts": FakeTable(),
            "order_events": FakeTable(),
            "audit_log": FakeTable(),
            "dispatch_requests": FakeTable(),
            "checkout_groups": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


@pytest.fixture
def admin_orders_app() -> Any:
    return create_app()


@pytest.fixture
def admin_orders_client(admin_orders_app: Any) -> Generator[TestClient, None, None]:
    with TestClient(admin_orders_app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def fake_client(monkeypatch: pytest.MonkeyPatch) -> FakeSupabaseClient:
    client = FakeSupabaseClient()
    service_wrapper = MagicMock()
    service_wrapper.client = client
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.routers.admin_orders.get_supabase_client", lambda: service_wrapper)
    monkeypatch.setattr(
        "app.core.admin_audit.get_supabase_service_client",
        lambda: service_wrapper,
    )
    return client


def _mock_verify(monkeypatch: pytest.MonkeyPatch, user_id: str = ADMIN_ID) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )


def _mock_roles(monkeypatch: pytest.MonkeyPatch, roles_by_user: dict[str, frozenset[str]]) -> None:
    def fake_load(user_id: str, service_client: Any) -> frozenset[str]:
        _ = service_client
        return roles_by_user.get(user_id, frozenset())

    monkeypatch.setattr("app.core.auth._load_user_roles", fake_load)


def _mock_audit_insert(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    inserted: list[dict[str, Any]] = []

    class AuditQuery:
        def __init__(self, row: dict[str, Any]) -> None:
            self._row = row

        def execute(self) -> MagicMock:
            inserted.append(self._row)
            return MagicMock(data=[{**self._row, "id": "audit-0001"}])

    class AuditTable:
        def insert(self, row: dict[str, Any]) -> AuditQuery:
            return AuditQuery(row)

    audit_client = MagicMock()
    audit_client.client.table.side_effect = lambda name: (
        AuditTable() if name == "audit_log" else MagicMock()
    )
    monkeypatch.setattr(
        "app.core.admin_audit.get_supabase_service_client",
        lambda: audit_client,
    )
    return inserted


def _seed_search_fixtures(fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows.append(
        {
            "id": VENDOR_ID,
            "display_name": "Lusaka Electronics",
            "slug": "lusaka-electronics",
        }
    )
    fake.tables["profiles"].rows.append(
        {
            "id": CUSTOMER_ID,
            "phone": "+260971234567",
            "display_name": "Jane Customer",
        }
    )
    fake.tables["orders"].rows.extend(
        [
            {
                "id": ORDER_ID,
                "status": "processing",
                "fulfilment": "delivery",
                "vendor_id": VENDOR_ID,
                "customer_id": CUSTOMER_ID,
                "checkout_group_id": CHECKOUT_GROUP_ID,
                "cod": False,
                "delivery_fee_ngwee": 0,
                "created_at": "2026-01-01T10:00:00+00:00",
            },
            {
                "id": ORDER_B_ID,
                "status": "placed",
                "fulfilment": "pickup",
                "vendor_id": VENDOR_ID,
                "customer_id": CUSTOMER_ID,
                "checkout_group_id": CHECKOUT_GROUP_ID,
                "cod": True,
                "delivery_fee_ngwee": 0,
                "created_at": "2026-01-02T10:00:00+00:00",
            },
        ]
    )
    fake.tables["ledger_accounts"].rows.extend(
        [
            {"id": ESCROW_ACCOUNT_ID, "kind": "escrow", "vendor_id": None},
            {"id": CASH_ACCOUNT_ID, "kind": "platform_cash", "vendor_id": None},
        ]
    )


def test_search_by_order_id(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.get(
        f"/admin/orders/search?order_id={ORDER_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == ORDER_ID


def test_search_by_phone(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.get(
        "/admin/orders/search?phone=971234567",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_search_by_vendor(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.get(
        "/admin/orders/search?vendor=lusaka",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_search_by_status(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.get(
        "/admin/orders/search?status=placed",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["status"] == "placed"


def test_dual_note_enforcement_missing_reason() -> None:
    with pytest.raises(AppError) as exc_info:
        enforce_dual_note(reason="", confirmation_phrase=MANUAL_ESCROW_CONFIRMATION_PHRASE)
    assert exc_info.value.code == "validation_error"


def test_dual_note_enforcement_missing_confirmation() -> None:
    with pytest.raises(AppError):
        enforce_dual_note(reason="Customer dispute hold", confirmation_phrase="")


def test_dual_note_enforcement_wrong_phrase() -> None:
    with pytest.raises(AppError) as exc_info:
        enforce_dual_note(reason="Hold funds", confirmation_phrase="WRONG")
    assert "confirmation_phrase" in exc_info.value.message.lower() or exc_info.value.details


def test_manual_escrow_rejects_missing_confirmation_via_api(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.post(
        f"/admin/orders/{ORDER_ID}/escrow",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "operation": "hold",
            "amount_ngwee": 50000,
            "reason": "Manual review",
            "confirmation_phrase": "",
        },
    )
    assert response.status_code == 422


def test_manual_escrow_raises_when_engine_unavailable(
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The ledger engine ships in the same package as the router, so a None loader
    # means a genuine misconfiguration — a manual escrow must fail loudly, never
    # post through the old non-audited stub path (M08-P05).
    monkeypatch.setattr("app.routers.admin_orders._load_ledger_post_transaction", lambda: None)
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    _seed_search_fixtures(fake_client)

    with pytest.raises(AppError) as exc:
        post_manual_escrow_transaction(
            order_id=ORDER_ID,
            operation="hold",
            amount_ngwee=25000,
            reason="Investigate delivery dispute",
            confirmation_phrase=MANUAL_ESCROW_CONFIRMATION_PHRASE,
            actor_id=ADMIN_ID,
            service_client=service_wrapper,
        )
    assert exc.value.code == "ledger_engine_unavailable"


def test_manual_escrow_posts_via_ledger_engine(
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posted = MagicMock()
    posted.id = "led-txn-1"
    engine_call = MagicMock(return_value=posted)
    monkeypatch.setattr(
        "app.routers.admin_orders._load_ledger_post_transaction", lambda: engine_call
    )
    service_wrapper = MagicMock()
    service_wrapper.client = fake_client
    _seed_search_fixtures(fake_client)

    result = post_manual_escrow_transaction(
        order_id=ORDER_ID,
        operation="hold",
        amount_ngwee=25000,
        reason="Investigate delivery dispute",
        confirmation_phrase=MANUAL_ESCROW_CONFIRMATION_PHRASE,
        actor_id=ADMIN_ID,
        service_client=service_wrapper,
    )
    engine_call.assert_called_once()
    assert result.transaction_id == "led-txn-1"
    assert result.manual is True
    assert result.balance_sum_ngwee == 0
    assert len(result.postings) == 2


def test_non_admin_forbidden(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch, OTHER_USER_ID)
    _mock_roles(monkeypatch, {OTHER_USER_ID: frozenset({"customer"})})
    _seed_search_fixtures(fake_client)

    response = admin_orders_client.get(
        f"/admin/orders/search?order_id={ORDER_ID}",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 403


def test_illegal_intervention_rejected(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.orders.state import OrderTransitionError

    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)

    def raise_illegal(**_kwargs: object) -> None:
        raise OrderTransitionError(
            "No transition for placed + ship",
            from_status="placed",
            event="ship",
            actor_role="admin",
        )

    monkeypatch.setattr("app.routers.admin_orders.transition_order", raise_illegal)

    response = admin_orders_client.post(
        f"/admin/orders/{ORDER_B_ID}/intervene",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "event": "ship",
            "reason": "Force ship from admin",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "order_invalid_transition"


def test_dispatch_records_timeline_note(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.orders.state import OrderStatus, TransitionOutcome

    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)

    captured: dict[str, str] = {}

    def fake_transition(**kwargs: object) -> TransitionOutcome:
        captured["note"] = str(kwargs["note"])
        return TransitionOutcome(
            order_id=ORDER_ID,
            from_status=OrderStatus.PROCESSING,
            to_status=OrderStatus.SHIPPED,
            event=OrderEvent.SHIP,
            actor_id=ADMIN_ID,
            note=str(kwargs["note"]),
        )

    monkeypatch.setattr("app.routers.admin_orders.transition_order", fake_transition)
    monkeypatch.setattr(
        "app.services.orders.state.fetch_latest_audit_event",
        lambda _order_id: {
            "actor": ADMIN_ID,
            "from_status": "processing",
            "to_status": "shipped",
            "note": captured.get("note", ""),
            "id": "timeline-event-1",
        },
    )

    response = admin_orders_client.post(
        f"/admin/orders/{ORDER_ID}/dispatch",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "courier": "yango",
            "tracking_note": "Driver en route, plate BAK 1234",
            "event": OrderEvent.SHIP.value,
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["to_status"] == "shipped"
    assert payload["timeline_event_id"] == "timeline-event-1"
    assert "[dispatch]" in captured["note"]
    assert "Yango" in captured["note"]
    assert "BAK 1234" in captured["note"]


def test_search_without_criteria_lists_recent_orders_with_totals(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)
    fake_client.tables["orders"].rows[0].update(
        {"delivery_fee_ngwee": 2500, "coupon_discount_ngwee": 1000, "platform_fee_ngwee": 300}
    )
    fake_client.tables["order_items"].rows.extend(
        [
            {"order_id": ORDER_ID, "qty": 2, "unit_price_ngwee": 10000},
            {"order_id": ORDER_ID, "qty": 1, "unit_price_ngwee": 550},
            {"order_id": ORDER_B_ID, "qty": 1, "unit_price_ngwee": 40000},
        ]
    )

    response = admin_orders_client.get(
        "/admin/orders/search",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert [item["id"] for item in data] == [ORDER_B_ID, ORDER_ID]
    assert data[0]["total_ngwee"] == 40000
    # Items 20550 + delivery 2500 + platform fee 300 - coupon 1000.
    assert data[1]["total_ngwee"] == 22350
    assert data[1]["customer_display_name"] == "Jane Customer"


def test_order_totals_read_every_item_row(
    fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.orders.admin_lists._ITEMS_PAGE_SIZE", 2)
    fake_client.tables["order_items"].rows.extend(
        {"id": str(number), "order_id": ORDER_ID, "qty": 1, "unit_price_ngwee": 1000}
        for number in range(5)
    )
    assert load_order_totals(fake_client, [{"id": ORDER_ID}]) == {ORDER_ID: 5000}


def test_recent_orders_page_with_before_cursor(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    first = admin_orders_client.get("/admin/orders/search?limit=1", headers=headers).json()
    assert [item["id"] for item in first] == [ORDER_B_ID]
    second = admin_orders_client.get(
        "/admin/orders/search",
        params={"limit": 1, "before": first[-1]["created_at"]},
        headers=headers,
    ).json()
    assert [item["id"] for item in second] == [ORDER_ID]
    assert (
        admin_orders_client.get("/admin/orders/search?limit=0", headers=headers).status_code == 422
    )


def test_recent_orders_still_require_order_permission(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch, USER_ID)
    _mock_roles(monkeypatch, {USER_ID: frozenset({"customer"})})
    _seed_search_fixtures(fake_client)
    response = admin_orders_client.get(
        "/admin/orders/search",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
    )
    assert response.status_code == 403


def _post_escrow(client: TestClient) -> Any:
    return client.post(
        f"/admin/orders/{ORDER_ID}/escrow",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "operation": "hold",
            "amount_ngwee": 50000,
            "reason": "Manual review",
            "confirmation_phrase": "MANUAL ESCROW",
        },
    )


def test_manual_escrow_is_off_by_default_and_posts_nothing(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)

    with patch("app.routers.admin_orders.post_manual_escrow_transaction") as post:
        response = _post_escrow(admin_orders_client)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "feature_disabled"
    post.assert_not_called()


def test_manual_escrow_runs_only_when_flag_is_on(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)

    with (
        patch("app.services.coupons.store.flag_enabled", return_value=True),
        patch("app.routers.admin_orders.post_manual_escrow_transaction") as post,
    ):
        post.side_effect = RuntimeError("reached the ledger")
        _post_escrow(admin_orders_client)

    post.assert_called_once()


def _post_release(client: TestClient, amount: int) -> Any:
    return client.post(
        f"/admin/orders/{ORDER_ID}/escrow",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={
            "operation": "release",
            "amount_ngwee": amount,
            "reason": "Manual review",
            "confirmation_phrase": "MANUAL ESCROW",
        },
    )


def _flag_on_setup(fake_client: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)


def test_manual_release_larger_than_held_is_refused_and_posts_nothing(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag_on_setup(fake_client, monkeypatch)
    with (
        patch("app.services.coupons.store.flag_enabled", return_value=True),
        patch(
            "app.services.escrow.release_accounting.release_remainder_snapshot",
            return_value=(10_000, 0, 0),
        ),
        patch("app.routers.admin_orders.post_manual_escrow_transaction") as post,
    ):
        response = _post_release(admin_orders_client, 10_001)  # held + 1
    assert response.status_code == 409
    body = response.json()["error"]
    assert body["code"] == "escrow_release_exceeds_held"
    assert body["details"]["held_ngwee"] == 10_000
    post.assert_not_called()


def test_manual_release_equal_to_held_is_allowed(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag_on_setup(fake_client, monkeypatch)
    with (
        patch("app.services.coupons.store.flag_enabled", return_value=True),
        patch(
            "app.services.escrow.release_accounting.release_remainder_snapshot",
            return_value=(10_000, 0, 0),
        ),
        patch("app.routers.admin_orders.post_manual_escrow_transaction") as post,
    ):
        post.side_effect = RuntimeError("reached the ledger")
        _post_release(admin_orders_client, 10_000)
    post.assert_called_once()


def test_manual_release_with_unreadable_balance_fails_closed(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag_on_setup(fake_client, monkeypatch)
    with (
        patch("app.services.coupons.store.flag_enabled", return_value=True),
        patch(
            "app.services.escrow.release_accounting.release_remainder_snapshot",
            side_effect=ReleaseAccountingError("ledger_lookup_failed"),
        ),
        patch("app.routers.admin_orders.post_manual_escrow_transaction") as post,
    ):
        response = _post_release(admin_orders_client, 100)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "escrow_balance_lookup_failed"
    post.assert_not_called()


def test_manual_hold_is_not_capped_by_held_balance(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag_on_setup(fake_client, monkeypatch)
    with (
        patch("app.services.coupons.store.flag_enabled", return_value=True),
        patch(
            "app.services.escrow.release_accounting.release_remainder_snapshot",
            return_value=(0, 0, 0),
        ),
        patch("app.routers.admin_orders.post_manual_escrow_transaction") as post,
    ):
        post.side_effect = RuntimeError("reached the ledger")
        _post_escrow(admin_orders_client)
    post.assert_called_once()


def test_manual_release_posts_with_atomic_guard_and_hold_does_not() -> None:
    from app.routers.admin_orders import post_manual_escrow_transaction

    class _Posted:
        id = "txn-1"

    for operation, expect_guard in (("release", True), ("hold", False)):
        with patch("app.services.ledger.engine.post_transaction", return_value=_Posted()) as post:
            post_manual_escrow_transaction(
                order_id=ORDER_ID,
                operation=operation,  # type: ignore[arg-type]
                amount_ngwee=500,
                reason="Manual review",
                confirmation_phrase="MANUAL ESCROW",
                actor_id=ADMIN_ID,
                service_client=None,  # type: ignore[arg-type]
            )
        kwargs = post.call_args.kwargs
        assert ("precondition_sql" in kwargs) is expect_guard
        if expect_guard:
            assert "order_escrow:" in kwargs["precondition_sql"]
            assert "escrow_release_exceeds_held" in kwargs["precondition_sql"]


def test_manual_release_guard_abort_inside_transaction_maps_to_409() -> None:
    from app.errors import AppError
    from app.routers.admin_orders import post_manual_escrow_transaction
    from app.services.ledger.engine import LedgerError

    with patch(
        "app.services.ledger.engine.post_transaction",
        side_effect=LedgerError("ledger post failed: escrow_release_exceeds_held"),
    ):
        with pytest.raises(AppError) as exc:
            post_manual_escrow_transaction(
                order_id=ORDER_ID,
                operation="release",
                amount_ngwee=500,
                reason="Manual review",
                confirmation_phrase="MANUAL ESCROW",
                actor_id=ADMIN_ID,
                service_client=None,  # type: ignore[arg-type]
            )
    assert exc.value.http_status == 409
    assert exc.value.code == "escrow_release_exceeds_held"


def test_escrow_amount_has_a_sanity_ceiling(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag_on_setup(fake_client, monkeypatch)
    response = _post_release(admin_orders_client, 1_000_000_001)
    assert response.status_code == 422


# ---- Customer phone numbers: full only for admins who contact the customer -------------------


def _grant(monkeypatch: pytest.MonkeyPatch, permissions: frozenset[str]) -> None:
    monkeypatch.setattr("app.core.admin_pii.load_admin_permissions", lambda _u, _c: permissions)


@pytest.mark.parametrize("permission", ["finance.operate", "logistics.manage"])
def test_search_and_detail_show_full_phone_to_contacting_admins(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    permission: str,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({permission}))
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    found = admin_orders_client.get("/admin/orders/search?phone=971234567", headers=headers)
    assert [row["customer_phone"] for row in found.json()] == ["+260971234567"] * 2
    detail = admin_orders_client.get(f"/admin/orders/{ORDER_ID}", headers=headers)
    assert detail.json()["customer_phone"] == "+260971234567"


def test_search_and_detail_mask_phone_for_other_admins(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({"finance.read", "support.manage"}))
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    # A full number still finds the orders, but the answer carries only the last four digits.
    by_phone = admin_orders_client.get(
        "/admin/orders/search?phone=%2B260971234567", headers=headers
    )
    by_q = admin_orders_client.get("/admin/orders/search?q=971234567", headers=headers)
    recent = admin_orders_client.get("/admin/orders/search", headers=headers)
    for response in (by_phone, by_q, recent):
        assert response.status_code == 200
        assert len(response.json()) == 2
        assert [row["customer_phone"] for row in response.json()] == ["••••4567"] * 2
        assert "971234567" not in response.text
    detail = admin_orders_client.get(f"/admin/orders/{ORDER_ID}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["customer_phone"] == "••••4567"
    assert "971234567" not in detail.text


@pytest.mark.parametrize(
    ("permission", "shown"),
    [("logistics.manage", "+260966000111"), ("finance.read", "••••0111")],
)
def test_detail_falls_back_to_the_phone_typed_at_checkout(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    permission: str,
    shown: str,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({permission}))
    _seed_search_fixtures(fake_client)
    fake_client.tables["profiles"].rows[0]["phone"] = None
    fake_client.tables["orders"].rows[0]["status"] = "ready"
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260966000111"}
    )
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    body = admin_orders_client.get(f"/admin/orders/{ORDER_ID}", headers=headers).json()

    assert body["customer_phone"] == shown
    assert body["customer_phone_unverified"] is True


def test_detail_keeps_the_checkout_phone_back_outside_the_delivery_window(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({"logistics.manage"}))
    _seed_search_fixtures(fake_client)
    fake_client.tables["profiles"].rows[0]["phone"] = None
    fake_client.tables["orders"].rows[0]["status"] = "completed"
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260966000111"}
    )
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    response = admin_orders_client.get(f"/admin/orders/{ORDER_ID}", headers=headers)

    assert response.json()["customer_phone"] is None
    assert "260966000111" not in response.text


def test_masked_admin_finds_orders_only_by_complete_number_or_last_four(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({"finance.read"}))
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    def count(query: str) -> int:
        response = admin_orders_client.get(f"/admin/orders/search?{query}", headers=headers)
        assert response.status_code == 200
        return len(response.json())

    for found in ("phone=0971234567", "phone=260971234567", "q=%2B260971234567", "q=4567"):
        assert count(found) == 2, found
    # Partial numbers cannot be used to rebuild the hidden digits.
    for partial in ("phone=9712345", "q=04567", "q=14567", "q=971234"):
        assert count(partial) == 0, partial
    # A contacting admin keeps partial search.
    _grant(monkeypatch, frozenset({"logistics.manage"}))
    assert count("phone=9712345") == 2


@pytest.mark.parametrize(
    "query",
    [
        {"order_id": ORDER_ID[:8]},
        {"order_id": f"#{ORDER_ID[:8].upper()}"},
        {"q": ORDER_ID[:8]},
        {"phone": "0971234567", "status": "processing"},
    ],
)
def test_search_finds_an_order_by_its_number_or_a_local_phone_number(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
    query: dict[str, str],
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)
    response = admin_orders_client.get(
        "/admin/orders/search", params=query, headers={"Authorization": f"Bearer {VALID_TOKEN}"}
    )
    assert response.status_code == 200, response.text
    assert [row["id"] for row in response.json()] == [ORDER_ID]


def test_unknown_order_number_finds_nothing(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}
    response = admin_orders_client.get("/admin/orders/search?order_id=ffffffff", headers=headers)
    assert response.status_code == 200
    assert response.json() == []
    response = admin_orders_client.get("/admin/orders/search?order_id=fffffff", headers=headers)
    assert response.status_code == 422


def test_text_search_with_digits_does_not_hit_customer_phones(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({"finance.operate"}))
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}
    for text in ("Shop 71", "a1b2c3d4"):
        response = admin_orders_client.get(f"/admin/orders/search?q={text}", headers=headers)
        assert response.status_code == 200
        assert response.json() == [], text


def test_masked_admin_partial_phone_with_status_returns_nothing(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _grant(monkeypatch, frozenset({"finance.read"}))
    _seed_search_fixtures(fake_client)
    headers = {"Authorization": f"Bearer {VALID_TOKEN}"}

    def count(query: str) -> int:
        response = admin_orders_client.get(f"/admin/orders/search?{query}", headers=headers)
        assert response.status_code == 200, response.text
        return len(response.json())

    assert count("phone=9712345&status=placed") == 0
    assert count("phone=4567") == 2  # last four from the phone box
    assert count("phone=0971234567&status=placed") == 1


def _intervene(client: TestClient, order_id: str, **body: object) -> Any:
    return client.post(
        f"/admin/orders/{order_id}/intervene",
        headers={"Authorization": f"Bearer {VALID_TOKEN}"},
        json={"event": "cancel", "reason": "Refused at the door", **body},
    )


def _capture_transition(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    from app.services.orders.state import OrderStatus, TransitionOutcome

    calls: list[dict[str, object]] = []

    def fake_transition(**kwargs: object) -> TransitionOutcome:
        calls.append(kwargs)
        return TransitionOutcome(
            order_id=ORDER_ID,
            from_status=OrderStatus.SHIPPED,
            to_status=OrderStatus.CANCELLED,
            event=OrderEvent.CANCEL,
            actor_id=ADMIN_ID,
            note="x",
        )

    monkeypatch.setattr("app.routers.admin_orders.transition_order", fake_transition)
    return calls


def test_cancel_shipped_order_puts_stock_back_only_when_admin_says_goods_returned(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_ID:
            row["status"] = "shipped"
    calls = _capture_transition(monkeypatch)

    assert _intervene(admin_orders_client, ORDER_ID).status_code == 200
    assert calls[-1]["return_restock"] is False  # old behaviour is the default
    assert calls[-1]["require_no_courier_job"] is False

    assert _intervene(admin_orders_client, ORDER_ID, goods_returned=True).status_code == 200
    assert calls[-1]["return_restock"] is True
    # The open-courier-job check must run on the locked order row, not only before it.
    assert calls[-1]["require_no_courier_job"] is True


def _shipped_order(fake_client: FakeSupabaseClient) -> None:
    _seed_search_fixtures(fake_client)
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_ID:
            row["status"] = "shipped"


def test_only_a_full_admin_can_mark_goods_returned(fake_client: FakeSupabaseClient) -> None:
    from app.core.auth import CurrentUser
    from app.errors import AppError
    from app.routers.admin_orders import _assert_goods_returned_allowed

    class Wrapper:
        client = fake_client

    restricted = CurrentUser(
        id=ADMIN_ID, roles=frozenset({"rbac_scoped", "finance.operate"}), token="t"
    )
    with pytest.raises(AppError) as refused:
        _assert_goods_returned_allowed(Wrapper(), restricted, order_id=ORDER_ID, status="shipped")
    assert refused.value.http_status == 403
    assert "full admin" in refused.value.message

    for role in ("admin", "superadmin"):
        full = CurrentUser(id=ADMIN_ID, roles=frozenset({role}), token="t")
        _assert_goods_returned_allowed(Wrapper(), full, order_id=ORDER_ID, status="shipped")


def test_goods_returned_waits_for_an_open_courier_job(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _shipped_order(fake_client)
    fake_client.tables["dispatch_requests"].rows.append(
        {"id": "d1", "order_id": ORDER_ID, "status": "picked_up"}
    )
    calls = _capture_transition(monkeypatch)

    response = _intervene(admin_orders_client, ORDER_ID, goods_returned=True)
    assert response.status_code == 409
    assert calls == []


def test_goods_returned_is_refused_unless_the_order_is_shipped(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)  # ORDER_B_ID is "placed"
    calls = _capture_transition(monkeypatch)

    response = _intervene(admin_orders_client, ORDER_B_ID, goods_returned=True)
    assert response.status_code == 400
    assert calls == []


def test_goods_returned_only_goes_with_cancel(
    admin_orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_verify(monkeypatch)
    _mock_roles(monkeypatch, {ADMIN_ID: frozenset({"admin"})})
    _mock_audit_insert(monkeypatch)
    _seed_search_fixtures(fake_client)
    calls = _capture_transition(monkeypatch)

    response = _intervene(admin_orders_client, ORDER_ID, event="ship", goods_returned=True)
    assert response.status_code == 422
    assert calls == []
