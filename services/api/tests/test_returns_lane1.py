"""M09-P07 — returns lane 1 (faulty/wrong) tests.

CI: unit tests only; DB integration tests require psql locally.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.services.identity import AuthLookupError
from app.services.ledger.engine import PostedTransaction
from app.services.refunds.execute import RefundExecutionResult, RefundPhase
from app.services.returns import lane1 as lane1_service
from fastapi import FastAPI
from fastapi.testclient import TestClient

CUSTOMER_A_ID = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
VENDOR_OWNER_A = "33333333-3333-3333-3333-333333333333"
VENDOR_OWNER_B = "44444444-4444-4444-4444-444444444444"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_ITEM_A_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
RETURN_A_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
ITEM_NGWEE = 100_000
DELIVERY_NGWEE = 5_000
EVIDENCE_PATH = f"orders/{CUSTOMER_A_ID}/{ORDER_A_ID}/evidence-1.jpg"


@pytest.fixture(autouse=True)
def _lane1_ledger_prereqs_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Accept-path unit tests avoid Postgres; ledger preflight is covered separately."""
    monkeypatch.setattr(
        "app.services.returns.lane1._prepare_lane1_accept_ledger",
        lambda **_kwargs: None,
    )


@pytest.fixture(autouse=True)
def _payouts_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """These refund-path tests exercise behaviour with payouts ON (unchanged).

    The payouts-OFF refusal is covered by tests/test_refund_payout_guard.py.
    """
    monkeypatch.setenv("PAYOUTS_ENABLED", "true")


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._in_filter: tuple[str, list[Any]] | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def is_(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("is", column, None if value == "null" else value))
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
            self._parent.rows.append(row)
            return MagicMock(data=[row], count=None)

        if self._pending_op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict[str, Any]] = []
            for row in self._parent.rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return MagicMock(data=updated, count=None)

        rows = self._filtered_rows()
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _matches(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            if op in ("eq", "is") and row.get(column) != value:
                return False
        if self._in_filter is not None:
            column, values = self._in_filter
            if row.get(column) not in values:
                return False
        return True

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op in ("eq", "is"):
                rows = [row for row in rows if row.get(column) == value]
        if self._in_filter is not None:
            column, values = self._in_filter
            rows = [row for row in rows if row.get(column) in values]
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
            "order_items": FakeTable(),
            "order_events": FakeTable(),
            "returns": FakeTable(),
            "disputes": FakeTable(),
            "vendors": FakeTable(),
            "profiles": FakeTable(),
            "notification_outbox": FakeTable(),
            "platform_config": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        if name not in self.tables:
            self.tables[name] = FakeTable()
        return self.tables[name]

    def rpc(self, *_args: Any, **_kwargs: Any) -> MagicMock:
        payload = MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}])
        return MagicMock(execute=MagicMock(return_value=payload))


class _FakeServiceWrapper:
    def __init__(self, client: FakeSupabaseClient) -> None:
        self.client = client


def _seed_fixture(
    fake: FakeSupabaseClient,
    *,
    customer_id: str = CUSTOMER_A_ID,
    vendor_id: str = VENDOR_A_ID,
    vendor_owner_id: str = VENDOR_OWNER_A,
    delivered_at: datetime | None = None,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_A_ID,
            "customer_id": customer_id,
            "vendor_id": vendor_id,
            "delivery_fee_ngwee": DELIVERY_NGWEE,
            "status": "delivered",
        }
    )
    fake.tables["order_items"].rows.append(
        {
            "id": ORDER_ITEM_A_ID,
            "order_id": ORDER_A_ID,
            "qty": 1,
            "unit_price_ngwee": ITEM_NGWEE,
            "title_snapshot": "Test widget",
        }
    )
    fake.tables["vendors"].rows.append(
        {"id": vendor_id, "owner_user_id": vendor_owner_id},
    )
    fake.tables["profiles"].rows.append(
        {"id": customer_id, "phone": "+260971234567"},
    )
    if delivered_at is not None:
        fake.tables["order_events"].rows.append(
            {
                "order_id": ORDER_A_ID,
                "to_status": "delivered",
                "created_at": delivered_at.isoformat(),
            }
        )


def _make_client(
    *,
    user_id: str,
    roles: frozenset[str],
    fake: FakeSupabaseClient,
) -> TestClient:
    app: FastAPI = create_app()

    async def override_current_user() -> CurrentUser:
        return CurrentUser(id=user_id, roles=roles, token="test-token")

    def override_service_client() -> _FakeServiceWrapper:
        return _FakeServiceWrapper(fake)

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_supabase_client] = override_service_client
    return TestClient(app, raise_server_exceptions=False)


def test_window_enforcement_47h59m_ok() -> None:
    fake = FakeSupabaseClient()
    delivered_at = datetime.now(tz=UTC) - timedelta(hours=47, minutes=59)
    _seed_fixture(fake, delivered_at=delivered_at)

    with patch("app.services.returns.lane1.enqueue_outbox_row"):
        row = lane1_service.create_lane1_return(
            _FakeServiceWrapper(fake),
            order_item_id=ORDER_ITEM_A_ID,
            customer_id=CUSTOMER_A_ID,
            evidence_paths=[EVIDENCE_PATH],
            now=datetime.now(tz=UTC),
        )

    assert row["lane"] == 1
    assert row["status"] == "requested"


def test_window_enforcement_48h01m_blocked() -> None:
    fake = FakeSupabaseClient()
    delivered_at = datetime.now(tz=UTC) - timedelta(hours=48, minutes=1)
    _seed_fixture(fake, delivered_at=delivered_at)

    with pytest.raises(Exception) as exc_info:
        lane1_service.create_lane1_return(
            _FakeServiceWrapper(fake),
            order_item_id=ORDER_ITEM_A_ID,
            customer_id=CUSTOMER_A_ID,
            evidence_paths=[EVIDENCE_PATH],
            now=datetime.now(tz=UTC),
        )

    assert getattr(exc_info.value, "http_status", None) == 400


def test_evidence_gate_zero_photos_blocked() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))

    with pytest.raises(Exception) as exc_info:
        lane1_service.create_lane1_return(
            _FakeServiceWrapper(fake),
            order_item_id=ORDER_ITEM_A_ID,
            customer_id=CUSTOMER_A_ID,
            evidence_paths=[],
        )

    assert getattr(exc_info.value, "http_status", None) == 400


def test_refund_composition_item_plus_delivery_golden() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))

    preview = lane1_service.preview_lane1_breakdown(
        _FakeServiceWrapper(fake),
        order_item_id=ORDER_ITEM_A_ID,
        customer_id=CUSTOMER_A_ID,
    )
    breakdown = preview["fee_breakdown"]
    assert breakdown["item_ngwee"] == ITEM_NGWEE
    assert breakdown["delivery_ngwee"] == DELIVERY_NGWEE
    assert breakdown["total_ngwee"] == ITEM_NGWEE + DELIVERY_NGWEE
    assert breakdown["return_shipping_charged_to"] == "vendor"


@patch("app.services.returns.lane1.post_transaction")
@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_invokes_lane1_refund_and_shipping_ledger(
    mock_execute_refund: MagicMock,
    mock_post_transaction: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {
                "item_ngwee": ITEM_NGWEE,
                "delivery_ngwee": DELIVERY_NGWEE,
                "total_ngwee": ITEM_NGWEE + DELIVERY_NGWEE,
                "return_shipping_charged_to": "vendor",
            },
            "status": "requested",
        }
    )

    mock_execute_refund.return_value = RefundExecutionResult(
        refund_id=str(uuid4()),
        order_id=ORDER_A_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=ITEM_NGWEE + DELIVERY_NGWEE,
        payout_id=str(uuid4()),
        lenco_reference="pay-test",
        ledger_transaction_ids=("ledger-refund-1",),
        breakdown={},
        created=True,
    )
    mock_post_transaction.return_value = PostedTransaction(
        id="ledger-shipping-1",
        kind="clawback",
        idempotency_key=f"return-{RETURN_A_ID}-shipping",
        created=True,
    )

    result = lane1_service.vendor_accept_lane1_return(
        _FakeServiceWrapper(fake),
        return_id=RETURN_A_ID,
        vendor_owner_id=VENDOR_OWNER_A,
    )

    mock_execute_refund.assert_called_once()
    call_kwargs = mock_execute_refund.call_args.kwargs
    assert call_kwargs["order_id"] == ORDER_A_ID
    assert call_kwargs["lane"] == 1

    mock_post_transaction.assert_called_once()
    shipping_kwargs = mock_post_transaction.call_args.kwargs
    assert shipping_kwargs["idempotency_key"] == f"return-{RETURN_A_ID}-shipping"
    assert result["status"] == "completed"


@pytest.fixture(autouse=True)
def _verified_refund_destination(monkeypatch: pytest.MonkeyPatch) -> None:
    """By default the customer has a verified paying number (see the tests below for refusals)."""
    monkeypatch.setattr(
        "app.services.events.refund_jobs.load_customer_refund_destination",
        lambda *_a, **_k: ("+260971234567", "airtel"),
    )


def _requested_return(fake: FakeSupabaseClient) -> None:
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {},
            "status": "requested",
        }
    )


@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_refunds_the_verified_destination_and_its_rail(
    mock_execute_refund: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _requested_return(fake)
    # The profile phone is customer-editable; it must not be what gets paid.
    fake.tables["profiles"].rows[0]["phone"] = "+260979999999"
    mock_execute_refund.side_effect = RuntimeError("stop after the call")

    with pytest.raises(RuntimeError):
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    kwargs = mock_execute_refund.call_args.kwargs
    assert kwargs["customer_momo"] == "+260971234567"
    assert kwargs["customer_rail"] == "airtel"


@patch("app.services.returns.lane1.execute_refund")
@patch("app.services.returns.lane1._prepare_lane1_accept_ledger")
def test_vendor_accept_refuses_when_ledger_not_ready_and_writes_no_refund(
    mock_prepare_ledger: MagicMock,
    mock_execute_refund: MagicMock,
) -> None:
    mock_prepare_ledger.side_effect = AppError(
        code="ledger_account_unavailable",
        message="Vendor ledger is not ready for return shipping recovery",
        http_status=503,
    )
    fake = FakeSupabaseClient()
    _requested_return(fake)

    with pytest.raises(AppError) as caught:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert caught.value.code == "ledger_account_unavailable"
    assert caught.value.http_status == 503
    mock_execute_refund.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "requested"


@pytest.mark.parametrize(
    ("loader_result", "code", "status"),
    [
        (None, "refund.destination_unverified", 422),
        (AuthLookupError("gotrue down"), "refund.destination_check_unavailable", 503),
    ],
)
@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_refuses_without_a_verified_destination_and_changes_nothing(
    mock_execute_refund: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    loader_result: object,
    code: str,
    status: int,
) -> None:
    def loader(*_args: Any, **_kwargs: Any) -> object:
        if isinstance(loader_result, Exception):
            raise loader_result
        return loader_result

    monkeypatch.setattr("app.services.events.refund_jobs.load_customer_refund_destination", loader)
    fake = FakeSupabaseClient()
    _requested_return(fake)

    with pytest.raises(AppError) as caught:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert caught.value.code == code
    assert caught.value.http_status == status
    mock_execute_refund.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "requested"


def _contest_against(fake: FakeSupabaseClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The one-transaction contest, against the in-memory tables (real SQL: the pg tests)."""
    lock = threading.Lock()

    def contest_return(*, return_id: str, order_id: str, opener_id: str) -> str:
        with lock:
            row = next(r for r in fake.tables["returns"].rows if r["id"] == return_id)
            if row["status"] != "requested":
                raise AppError(
                    code="return_transition_conflict", message="conflict", http_status=409
                )
            row["status"] = "rejected"
            dispute_id = str(uuid4())
            fake.tables["disputes"].rows.append(
                {
                    "id": dispute_id,
                    "order_id": order_id,
                    "opener_user_id": opener_id,
                    "status": "open",
                }
            )
            return dispute_id

    monkeypatch.setattr(lane1_service, "contest_return", contest_return)


def test_vendor_contest_creates_dispute_row(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSupabaseClient()
    _contest_against(fake, monkeypatch)
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {},
            "status": "requested",
        }
    )

    result = lane1_service.vendor_contest_lane1_return(
        _FakeServiceWrapper(fake),
        return_id=RETURN_A_ID,
        vendor_owner_id=VENDOR_OWNER_A,
    )

    assert result["status"] == "rejected"
    assert len(fake.tables["disputes"].rows) == 1
    assert fake.tables["disputes"].rows[0]["status"] == "open"
    assert fake.tables["disputes"].rows[0]["order_id"] == ORDER_A_ID


def test_authz_cross_customer_404() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    client = _make_client(user_id=CUSTOMER_B_ID, roles=frozenset({"customer"}), fake=fake)

    response = client.post(
        "/returns",
        json={
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
        },
    )

    assert response.status_code == 404


def test_authz_cross_vendor_404() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["vendors"].rows.append(
        {"id": VENDOR_B_ID, "owner_user_id": VENDOR_OWNER_B},
    )
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {},
            "status": "requested",
        }
    )
    client = _make_client(user_id=VENDOR_OWNER_B, roles=frozenset({"vendor"}), fake=fake)

    response = client.post(
        f"/returns/{RETURN_A_ID}/respond",
        json={"action": "accept"},
    )

    assert response.status_code == 404


def test_lane2_requires_unused_declaration() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    client = _make_client(user_id=CUSTOMER_A_ID, roles=frozenset({"customer"}), fake=fake)

    response = client.post(
        "/returns",
        json={
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 2,
            "unused_declaration": False,
        },
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["details"]["reason"] == "unused_not_declared"


def test_submit_return_api_success() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    client = _make_client(user_id=CUSTOMER_A_ID, roles=frozenset({"customer"}), fake=fake)

    with patch("app.services.returns.lane1.enqueue_outbox_row"):
        response = client.post(
            "/returns",
            json={
                "order_item_id": ORDER_ITEM_A_ID,
                "lane": 1,
                "evidence_paths": [EVIDENCE_PATH],
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["lane"] == 1
    assert body["fee_breakdown"]["total_ngwee"] == ITEM_NGWEE + DELIVERY_NGWEE


def test_submit_return_non_owner_gets_404_not_gift_guard_details() -> None:
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["order_items"].rows[0]["is_offer_gift"] = True
    fake.tables["order_items"].rows[0]["offer_parent_item_id"] = "parent-secret"
    client = _make_client(user_id=CUSTOMER_B_ID, roles=frozenset({"customer"}), fake=fake)

    for lane in (1, 2):
        response = client.post(
            "/returns",
            json={"order_item_id": ORDER_ITEM_A_ID, "lane": lane, "unused_declaration": True},
        )
        assert response.status_code == 404
        assert "parent-secret" not in response.text


def test_cas_update_return_status_raises_conflict_on_stale_state() -> None:
    fake = FakeSupabaseClient()
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "status": "rejected",
        }
    )

    with pytest.raises(AppError) as exc_info:
        lane1_service._cas_update_return_status(
            _FakeServiceWrapper(fake),
            RETURN_A_ID,
            expected_status="requested",
            new_status="approved",
        )

    assert exc_info.value.code == "return_transition_conflict"
    assert exc_info.value.http_status == 409


@patch("app.services.returns.lane1.post_transaction")
@patch("app.services.returns.lane1.execute_refund")
def test_concurrent_accept_and_contest_exactly_one_wins(
    mock_execute_refund: MagicMock,
    mock_post_transaction: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import concurrent.futures

    fake = FakeSupabaseClient()
    _contest_against(fake, monkeypatch)
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {},
            "status": "requested",
        }
    )

    mock_execute_refund.return_value = RefundExecutionResult(
        refund_id=str(uuid4()),
        order_id=ORDER_A_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=ITEM_NGWEE + DELIVERY_NGWEE,
        payout_id=str(uuid4()),
        lenco_reference="pay-test",
        ledger_transaction_ids=("ledger-refund-1",),
        breakdown={},
        created=True,
    )
    mock_post_transaction.return_value = PostedTransaction(
        id="ledger-shipping-1",
        kind="clawback",
        idempotency_key=f"return-{RETURN_A_ID}-shipping",
        created=True,
    )

    def accept() -> object:
        try:
            return lane1_service.vendor_accept_lane1_return(
                _FakeServiceWrapper(fake),
                return_id=RETURN_A_ID,
                vendor_owner_id=VENDOR_OWNER_A,
            )
        except AppError as exc:
            if exc.code in {"return_transition_conflict", "validation_error"}:
                return None
            raise

    def contest() -> object:
        try:
            return lane1_service.vendor_contest_lane1_return(
                _FakeServiceWrapper(fake),
                return_id=RETURN_A_ID,
                vendor_owner_id=VENDOR_OWNER_A,
            )
        except AppError as exc:
            if exc.code in {"return_transition_conflict", "validation_error"}:
                return None
            raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(accept), executor.submit(contest)]
        results = [future.result() for future in futures]

    final_status = fake.tables["returns"].rows[0]["status"]
    assert final_status in {"approved", "rejected", "completed"}
    successes = [result for result in results if result is not None]
    assert len(successes) == 1
    assert len(fake.tables["disputes"].rows) <= 1


def test_concurrent_contest_exactly_one_wins_no_duplicate_dispute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import concurrent.futures

    fake = FakeSupabaseClient()
    _contest_against(fake, monkeypatch)
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [EVIDENCE_PATH],
            "fee_breakdown": {},
            "status": "requested",
        }
    )

    def contest() -> object:
        try:
            return lane1_service.vendor_contest_lane1_return(
                _FakeServiceWrapper(fake),
                return_id=RETURN_A_ID,
                vendor_owner_id=VENDOR_OWNER_A,
            )
        except AppError as exc:
            if exc.code in {"return_transition_conflict", "validation_error"}:
                return None
            raise

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(contest), executor.submit(contest)]
        results = [future.result() for future in futures]

    assert fake.tables["returns"].rows[0]["status"] == "rejected"
    successes = [result for result in results if result is not None]
    assert len(successes) == 1
    assert len(fake.tables["disputes"].rows) == 1


class _RefundRowsClient:
    """Minimal chain stub: .client.table().select().eq().execute().data."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = rows
        self.client = self

    def table(self, _name: str) -> _RefundRowsClient:
        return self

    def select(self, *_a: object) -> _RefundRowsClient:
        return self

    def eq(self, *_a: object) -> _RefundRowsClient:
        return self

    def execute(self) -> object:
        return type("R", (), {"data": self._rows})()


def test_delivery_already_refunded_only_for_other_active_refunds() -> None:
    from app.services.returns.lane1 import _delivery_already_refunded

    own = "return-b-refund"
    none = _RefundRowsClient([])
    assert not _delivery_already_refunded(none, order_id="o1", own_source_key=own)
    first = _RefundRowsClient(
        [
            {
                "source_key": "return-a-refund",
                "status": "completed",
                "breakdown": {"delivery_fee_ngwee": 5_000},
            }
        ]
    )
    assert _delivery_already_refunded(first, order_id="o1", own_source_key=own)
    failed = _RefundRowsClient(
        [
            {
                "source_key": "return-a-refund",
                "status": "failed",
                "breakdown": {"delivery_fee_ngwee": 5_000},
            }
        ]
    )
    assert not _delivery_already_refunded(failed, order_id="o1", own_source_key=own)
    replay = _RefundRowsClient(
        [{"source_key": own, "status": "completed", "breakdown": {"delivery_fee_ngwee": 5_000}}]
    )
    assert not _delivery_already_refunded(replay, order_id="o1", own_source_key=own)


@pytest.mark.parametrize(
    "breakdown",
    [{}, {"delivery_fee_ngwee": 0}, {"refund_ngwee": 60_000}, None],
    ids=["empty", "zero_delivery", "no_delivery_key", "no_breakdown"],
)
def test_delivery_not_counted_when_earlier_refund_carried_no_delivery(
    breakdown: dict[str, int] | None,
) -> None:
    """An active earlier refund that did NOT return delivery must not zero this one's."""
    from app.services.returns.lane1 import _delivery_already_refunded

    earlier = _RefundRowsClient(
        [{"source_key": "return-a-refund", "status": "awaiting_payout", "breakdown": breakdown}]
    )
    assert not _delivery_already_refunded(
        earlier,
        order_id="o1",
        own_source_key="return-b-refund",
    )


# --- Ledger preflight (#1162): fail closed before any money write -----------

from app.services.ledger.engine import LedgerAccountNotFoundError, LedgerError  # noqa: E402
from app.services.ledger.templates import TEMPLATE_REGISTRY, LedgerTemplate  # noqa: E402


def _rec(calls: list[str], name: str, ret: Any) -> Any:
    calls.append(name)
    return ret


_REAL_PREPARE = lane1_service._prepare_lane1_accept_ledger  # captured before the autouse no-op


def test_prepare_ledger_provisions_then_validates_clawback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(lane1_service, "resolve_account_id", lambda ref: _rec(calls, ref.kind, "x"))
    monkeypatch.setattr(
        lane1_service, "ensure_vendor_ledger_accounts", lambda vid: _rec(calls, "ensure", 2)
    )
    monkeypatch.setattr(
        lane1_service, "resolve_posting_account_ids", lambda legs: _rec(calls, "resolve", [])
    )
    _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=2500)
    assert calls == [
        "ensure",
        "escrow",
        "platform_cash",
        "delivery_revenue",
        "marketing_expense",
        "resolve",
    ]


def test_prepare_ledger_skips_clawback_validation_when_no_shipping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolve = MagicMock()
    monkeypatch.setattr(lane1_service, "ensure_vendor_ledger_accounts", lambda vid: 0)
    monkeypatch.setattr(lane1_service, "resolve_account_id", lambda ref: "x")
    monkeypatch.setattr(lane1_service, "resolve_posting_account_ids", resolve)
    _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=0)
    resolve.assert_not_called()


def test_prepare_ledger_provision_failure_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(_vid: str) -> int:
        raise LedgerError("db down")

    monkeypatch.setattr(lane1_service, "ensure_vendor_ledger_accounts", boom)
    with pytest.raises(AppError) as caught:
        _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=2500)
    assert (caught.value.code, caught.value.http_status) == ("ledger_account_unavailable", 503)


def test_prepare_ledger_missing_account_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_legs: object) -> list[Any]:
        raise LedgerAccountNotFoundError("vendor_payable")

    monkeypatch.setattr(lane1_service, "ensure_vendor_ledger_accounts", lambda vid: 2)
    monkeypatch.setattr(lane1_service, "resolve_account_id", lambda ref: "x")
    monkeypatch.setattr(lane1_service, "resolve_posting_account_ids", missing)
    with pytest.raises(AppError) as caught:
        _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=2500)
    assert (caught.value.code, caught.value.http_status) == ("ledger_account_unavailable", 503)


def test_prepare_ledger_missing_platform_account_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(ref: object) -> str:
        raise LedgerAccountNotFoundError("escrow")

    monkeypatch.setattr(lane1_service, "ensure_vendor_ledger_accounts", lambda vid: 2)
    monkeypatch.setattr(lane1_service, "resolve_account_id", missing)
    with pytest.raises(AppError) as caught:
        _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=0)
    assert (caught.value.code, caught.value.http_status) == ("ledger_account_unavailable", 503)


def test_preflight_legs_match_the_shipping_clawback_actually_posted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Parity: preflight validates exactly the template args the real post uses."""
    posted: dict[str, object] = {}

    def fake_post(**kwargs: object) -> object:
        posted.update(kwargs)
        return MagicMock(id="txn-1")

    monkeypatch.setattr(lane1_service, "post_transaction", fake_post)
    lane1_service._charge_return_shipping_to_vendor(
        return_id=RETURN_A_ID,
        order_id=ORDER_A_ID,
        vendor_id=VENDOR_A_ID,
        return_shipping_ngwee=2500,
    )

    seen: list[object] = []
    monkeypatch.setattr(lane1_service, "ensure_vendor_ledger_accounts", lambda vid: 2)
    monkeypatch.setattr(lane1_service, "resolve_account_id", lambda ref: "x")
    monkeypatch.setattr(
        lane1_service, "resolve_posting_account_ids", lambda legs: seen.append(legs)
    )
    _REAL_PREPARE(vendor_id=VENDOR_A_ID, return_shipping_ngwee=2500)

    expected = TEMPLATE_REGISTRY[LedgerTemplate.CLAWBACK](
        clawback_ngwee=posted["clawback_ngwee"], vendor_id=posted["vendor_id"]
    )
    assert posted["template"] == LedgerTemplate.CLAWBACK
    assert seen == [expected.legs]


# --- Resume from `approved` (#1172) -----------------------------------------


def _approved_return(fake: FakeSupabaseClient, *, updated_at: datetime | None) -> None:
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    row: dict[str, Any] = {
        "id": RETURN_A_ID,
        "order_item_id": ORDER_ITEM_A_ID,
        "lane": 1,
        "evidence_paths": [EVIDENCE_PATH],
        "fee_breakdown": {"item_ngwee": ITEM_NGWEE, "delivery_ngwee": DELIVERY_NGWEE},
        "status": "approved",
    }
    if updated_at is not None:
        row["updated_at"] = updated_at.isoformat()
    fake.tables["returns"].rows.append(row)


def _refund_result() -> RefundExecutionResult:
    return RefundExecutionResult(
        refund_id=str(uuid4()),
        order_id=ORDER_A_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=ITEM_NGWEE + DELIVERY_NGWEE,
        payout_id=str(uuid4()),
        lenco_reference="pay-test",
        ledger_transaction_ids=("ledger-refund-1",),
        breakdown={},
        created=False,
    )


@patch("app.services.returns.lane1.post_transaction")
@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_resumes_a_stale_approved_return_with_the_same_idempotency_keys(
    mock_execute_refund: MagicMock,
    mock_post_transaction: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=datetime.now(tz=UTC) - timedelta(minutes=10))
    mock_execute_refund.return_value = _refund_result()
    mock_post_transaction.return_value = PostedTransaction(
        id="ledger-shipping-1",
        kind="clawback",
        idempotency_key=f"return-{RETURN_A_ID}-shipping",
        created=False,
    )

    result = lane1_service.vendor_accept_lane1_return(
        _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
    )

    assert result["status"] == "completed"
    # Same keys as the first attempt => the refund/payout/clawback replay, never duplicate.
    mock_execute_refund.assert_called_once()
    assert mock_execute_refund.call_args.kwargs["idempotency_key"] == f"return-{RETURN_A_ID}-refund"
    mock_post_transaction.assert_called_once()
    assert (
        mock_post_transaction.call_args.kwargs["idempotency_key"]
        == f"return-{RETURN_A_ID}-shipping"
    )


@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_does_not_resume_a_recently_approved_return(
    mock_execute_refund: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=datetime.now(tz=UTC) - timedelta(seconds=20))

    with pytest.raises(AppError) as caught:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert (caught.value.code, caught.value.http_status) == ("return_accept_in_progress", 409)
    mock_execute_refund.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "approved"


@pytest.mark.parametrize("stamp", [None, "not-a-date"])
@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_fails_closed_on_missing_or_unparseable_approved_timestamp(
    mock_execute_refund: MagicMock, stamp: str | None
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=None)
    if stamp is not None:
        fake.tables["returns"].rows[0]["updated_at"] = stamp

    with pytest.raises(AppError) as caught:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert caught.value.code == "return_accept_in_progress"
    mock_execute_refund.assert_not_called()


@patch("app.services.returns.lane1.post_transaction")
@patch("app.services.returns.lane1.execute_refund")
def test_resume_that_fails_again_stays_approved_and_can_be_retried(
    mock_execute_refund: MagicMock,
    mock_post_transaction: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=datetime.now(tz=UTC) - timedelta(minutes=10))
    mock_execute_refund.side_effect = AppError(
        code="refund_failed", message="provider down", http_status=502
    )

    with pytest.raises(AppError):
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert fake.tables["returns"].rows[0]["status"] == "approved"
    mock_post_transaction.assert_not_called()


@pytest.mark.parametrize("status", ["completed", "rejected"])
@patch("app.services.returns.lane1.execute_refund")
def test_vendor_accept_still_refuses_terminal_returns(
    mock_execute_refund: MagicMock, status: str
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=None)
    fake.tables["returns"].rows[0]["status"] = status

    with pytest.raises(AppError) as caught:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )

    assert caught.value.http_status == 409
    mock_execute_refund.assert_not_called()


@pytest.mark.parametrize(
    ("age_seconds", "resumes"),
    [(119, False), (121, True)],
)
@patch("app.services.returns.lane1.post_transaction")
@patch("app.services.returns.lane1.execute_refund")
def test_resume_grace_window_boundary_is_two_minutes(
    mock_execute_refund: MagicMock,
    mock_post_transaction: MagicMock,
    age_seconds: int,
    resumes: bool,
) -> None:
    fake = FakeSupabaseClient()
    _approved_return(fake, updated_at=datetime.now(tz=UTC) - timedelta(seconds=age_seconds))
    mock_execute_refund.return_value = _refund_result()
    mock_post_transaction.return_value = PostedTransaction(
        id="ledger-shipping-1", kind="clawback", idempotency_key="k", created=False
    )

    if resumes:
        lane1_service.vendor_accept_lane1_return(
            _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
        )
        mock_execute_refund.assert_called_once()
    else:
        with pytest.raises(AppError) as caught:
            lane1_service.vendor_accept_lane1_return(
                _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
            )
        assert caught.value.code == "return_accept_in_progress"
        mock_execute_refund.assert_not_called()


@patch("app.services.returns.lane1.execute_refund")
def test_losing_the_resume_claim_does_no_money_work(
    mock_execute_refund: MagicMock,
) -> None:
    """Another resumer bumped updated_at after we read it: our conditional claim matches 0 rows."""
    fake = FakeSupabaseClient()
    old = datetime.now(tz=UTC) - timedelta(minutes=10)
    _approved_return(fake, updated_at=old)
    stale_read = dict(fake.tables["returns"].rows[0])
    # The winner's claim has since refreshed the stamp on the real row.
    fake.tables["returns"].rows[0]["updated_at"] = datetime.now(tz=UTC).isoformat()

    with patch.object(lane1_service, "_load_return_row", return_value=stale_read):
        with pytest.raises(AppError) as caught:
            lane1_service.vendor_accept_lane1_return(
                _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
            )

    assert (caught.value.code, caught.value.http_status) == ("return_transition_conflict", 409)
    mock_execute_refund.assert_not_called()


@pytest.mark.parametrize("status", ["requested", "approved", "completed"])
def test_lane1_refused_while_any_live_or_completed_return_owns_the_item(status: str) -> None:
    """A completed lane-2 (change-of-mind) return must block a lane-1 report too."""
    fake = FakeSupabaseClient()
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=5))
    fake.tables["returns"].rows.append(
        {"id": "prior", "order_item_id": ORDER_ITEM_A_ID, "lane": 2, "status": status}
    )

    with pytest.raises(AppError) as exc:
        lane1_service.create_lane1_return(
            _FakeServiceWrapper(fake),
            order_item_id=ORDER_ITEM_A_ID,
            customer_id=CUSTOMER_A_ID,
            evidence_paths=[EVIDENCE_PATH],
            now=datetime.now(tz=UTC),
        )
    assert exc.value.http_status == 409
