"""Tests for customer-scoped payment status polling and retry."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.payments.base import CollectionStatus, InitiateCollectionResult
from fastapi.testclient import TestClient

CUSTOMER_A_ID = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B_ID = "22222222-2222-2222-2222-222222222222"
CHECKOUT_GROUP_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
PAYMENT_A_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
TOKEN_A = "customer-a-token"
TOKEN_B = "customer-b-token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def neq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("neq", column, value))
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
                if self._row_matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return MagicMock(data=updated, count=len(updated))

        rows = self._apply_filters(list(self._parent.rows))
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: str(row.get(column, "")), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _row_matches(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            cell = row.get(column)
            if op == "eq" and cell != value:
                return False
            if op == "neq" and cell == value:
                return False
        return True

    def _apply_filters(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [row for row in rows if self._row_matches(row)]


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class EmptyConfigTable:
    """platform_config with no rows: pilot spending limits are off."""

    def select(self, *_args: Any, **_kwargs: Any) -> EmptyConfigTable:
        return self

    def in_(self, *_args: Any, **_kwargs: Any) -> EmptyConfigTable:
        return self

    def execute(self) -> MagicMock:
        return MagicMock(data=[])


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "checkout_groups": FakeTable(),
            "orders": FakeTable(),
            "payments": FakeTable(),
            "audit_log": FakeTable(),
            "platform_config": cast(Any, EmptyConfigTable()),
        }

    def rpc(self, name: str, params: dict[str, Any]) -> MagicMock:
        from tests.test_payment_state import FakeSupabaseClient as RpcFake

        return RpcFake.rpc(cast(Any, self), name, params)

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _mock_auth(monkeypatch: pytest.MonkeyPatch, user_id: str) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: frozenset({"customer"}),
    )


def _mock_supabase(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> MagicMock:
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    monkeypatch.setattr("app.core.auth.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: service_wrapper)
    return service_wrapper


def _auth_headers(token: str = TOKEN_A) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_group(
    fake: FakeSupabaseClient,
    *,
    customer_id: str = CUSTOMER_A_ID,
    total_ngwee: int = 25_000,
    status: str = "pending",
) -> None:
    fake.tables["checkout_groups"].rows.append(
        {
            "id": CHECKOUT_GROUP_ID,
            "customer_id": customer_id,
            "total_ngwee": total_ngwee,
            "status": status,
        }
    )


def _seed_order(
    fake: FakeSupabaseClient,
    *,
    order_id: str = ORDER_A_ID,
    customer_id: str = CUSTOMER_A_ID,
    cod: bool = False,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": order_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "customer_id": customer_id,
            "cod": cod,
            "created_at": "2026-07-10T10:00:00Z",
        }
    )


def _seed_payment(
    fake: FakeSupabaseClient,
    *,
    payment_id: str = PAYMENT_A_ID,
    status: str = "ussd_pushed",
    rail: str = "mtn",
    payer_phone: str = "+260971234567",
    created_at: str = "2026-07-10T10:00:00Z",
) -> None:
    fake.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": status,
            "amount_ngwee": 25_000,
            "rail": rail,
            "provider": "lenco",
            "lenco_reference": "ord-test-ref",
            "raw": {"payer_phone": payer_phone},
            "created_at": created_at,
            "updated_at": created_at,
        }
    )


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    return FakeSupabaseClient()


@pytest.fixture
def payment_status_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch, CUSTOMER_A_ID)
    _seed_group(fake_client)
    _seed_order(fake_client)
    _seed_payment(fake_client, status="ussd_pushed")
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


class TestPaymentStatusPoll:
    def test_poll_returns_m08_status_for_owner(
        self,
        payment_status_client: TestClient,
    ) -> None:
        response = payment_status_client.get(
            f"/payments/status?group={CHECKOUT_GROUP_ID}",
            headers=_auth_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ussd_pushed"
        assert payload["checkout_group_id"] == CHECKOUT_GROUP_ID
        assert payload["payment_id"] == PAYMENT_A_ID
        assert payload["amount_ngwee"] == 25_000
        assert payload["rail"] == "mtn"
        assert payload["order_id"] == ORDER_A_ID
        assert payload["cod"] is False

    def test_poll_by_payment_id(self, payment_status_client: TestClient) -> None:
        response = payment_status_client.get(
            f"/payments/status?payment={PAYMENT_A_ID}",
            headers=_auth_headers(),
        )
        assert response.status_code == 200
        assert response.json()["payment_id"] == PAYMENT_A_ID

    def test_poll_other_user_returns_403(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_B_ID)
        _seed_group(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_order(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_payment(fake_client)
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                f"/payments/status?group={CHECKOUT_GROUP_ID}",
                headers=_auth_headers(TOKEN_B),
            )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    def test_poll_cod_skips_payment_row(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_A_ID)
        _seed_group(fake_client)
        _seed_order(fake_client, cod=True)
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                f"/payments/status?group={CHECKOUT_GROUP_ID}",
                headers=_auth_headers(),
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "cod"
        assert payload["cod"] is True
        assert payload["payment_id"] is None

    @pytest.mark.parametrize(
        "status",
        ["initiated", "ussd_pushed", "pay_offline", "success", "failed", "expired", "cancelled"],
    )
    def test_poll_reflects_m08_payment_states(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
        status: str,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_A_ID)
        _seed_group(fake_client)
        _seed_order(fake_client)
        _seed_payment(fake_client, status=status)
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                f"/payments/status?group={CHECKOUT_GROUP_ID}",
                headers=_auth_headers(),
            )
        assert response.status_code == 200
        assert response.json()["status"] == status


@pytest.fixture(autouse=True)
def _allow_retry_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never hit the real limiter RPC from unit tests (429/fail-open tests override)."""
    monkeypatch.setattr(
        "app.routers.payment_status.bump_rate_counter",
        lambda **_kwargs: (True, 0),
    )


class TestPaymentRetry:
    @pytest.mark.asyncio
    async def test_retry_creates_new_payment_same_order_count(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_A_ID)
        _seed_group(fake_client)
        _seed_order(fake_client)
        _seed_payment(fake_client, status="expired")
        service_wrapper = _mock_supabase(monkeypatch, fake_client)

        strategy = MagicMock()
        strategy.initiate_collection = AsyncMock(
            return_value=InitiateCollectionResult(
                provider_reference="240730099",
                status=CollectionStatus.PENDING,
                amount_major="250.00",
            )
        )
        monkeypatch.setattr(
            "app.services.payments.initiate.get",
            lambda _provider: strategy,
        )

        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/payments/retry",
                headers=_auth_headers(),
                json={"checkout_group_id": CHECKOUT_GROUP_ID},
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["checkout_group_id"] == CHECKOUT_GROUP_ID
        assert payload["order_count"] == 1
        assert payload["payment_id"] != PAYMENT_A_ID
        assert payload["status"] == "ussd_pushed"
        assert len(fake_client.tables["payments"].rows) == 2
        assert len(fake_client.tables["orders"].rows) == 1

    def test_retry_rejected_while_payment_in_progress(
        self,
        payment_status_client: TestClient,
    ) -> None:
        response = payment_status_client.post(
            "/payments/retry",
            headers=_auth_headers(),
            json={"checkout_group_id": CHECKOUT_GROUP_ID},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "payment.in_progress"

    def test_retry_other_user_returns_403(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_B_ID)
        _seed_group(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_order(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_payment(fake_client, status="failed")
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/payments/retry",
                headers=_auth_headers(TOKEN_B),
                json={"checkout_group_id": CHECKOUT_GROUP_ID},
            )
        assert response.status_code == 403


class TestPaymentRetryHardening:
    def _setup(self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient) -> MagicMock:
        _mock_auth(monkeypatch, CUSTOMER_A_ID)
        _seed_group(fake_client)
        _seed_order(fake_client)
        _seed_payment(fake_client, status="expired")
        return _mock_supabase(monkeypatch, fake_client)

    def _post(self, service_wrapper: MagicMock, body: dict[str, Any]) -> Any:
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post("/payments/retry", headers=_auth_headers(), json=body)

    def test_retry_rate_limited_returns_429(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        service_wrapper = self._setup(monkeypatch, fake_client)
        monkeypatch.setattr(
            "app.routers.payment_status.bump_rate_counter",
            lambda **_kwargs: (False, 30),
        )
        response = self._post(service_wrapper, {"checkout_group_id": CHECKOUT_GROUP_ID})
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "rate_limited"
        # Rejected before any payment attempt is created.
        assert len(fake_client.tables["payments"].rows) == 1

    def test_retry_limiter_outage_fails_open(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        service_wrapper = self._setup(monkeypatch, fake_client)

        def boom(**_kwargs: Any) -> tuple[bool, int]:
            raise RuntimeError("limiter db down")

        monkeypatch.setattr("app.routers.payment_status.bump_rate_counter", boom)
        strategy = MagicMock()
        strategy.initiate_collection = AsyncMock(
            return_value=InitiateCollectionResult(
                provider_reference="240730100",
                status=CollectionStatus.PENDING,
                amount_major="250.00",
            )
        )
        monkeypatch.setattr("app.services.payments.initiate.get", lambda _provider: strategy)
        response = self._post(service_wrapper, {"checkout_group_id": CHECKOUT_GROUP_ID})
        assert response.status_code == 200

    def test_retry_invalid_payer_number_returns_422(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        service_wrapper = self._setup(monkeypatch, fake_client)
        response = self._post(
            service_wrapper,
            {"checkout_group_id": CHECKOUT_GROUP_ID, "payer_number": "12345"},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "checkout.invalid_payer_number"
        assert len(fake_client.tables["payments"].rows) == 1

    def test_retry_rejects_rail_that_does_not_match_the_number(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        service_wrapper = self._setup(monkeypatch, fake_client)
        response = self._post(
            service_wrapper,
            {
                "checkout_group_id": CHECKOUT_GROUP_ID,
                "payer_number": "+260971715270",
                "rail": "mtn",
            },
        )
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "checkout.rail_number_mismatch"
        assert error["details"]["detected_rail"] == "airtel"
        # No second collection was started for the wrong network.
        assert len(fake_client.tables["payments"].rows) == 1


class TestCancelUnansweredAttempt:
    def _post(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
        *,
        outcome: str,
        user: str = CUSTOMER_A_ID,
        token: str = TOKEN_A,
        cod: bool = False,
    ) -> Any:
        from app.services.payments.unanswered import UnansweredOutcome

        _mock_auth(monkeypatch, user)
        _seed_group(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_order(fake_client, customer_id=CUSTOMER_A_ID, cod=cod)
        _seed_payment(fake_client, status="initiated")
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        monkeypatch.setattr(
            "app.routers.payment_status.bump_rate_counter", lambda **_kwargs: (True, 0)
        )

        async def fake_cancel(*_a: Any, **_k: Any) -> UnansweredOutcome:
            return UnansweredOutcome(outcome)

        monkeypatch.setattr("app.routers.payment_status.cancel_unanswered_attempt", fake_cancel)
        monkeypatch.setattr("app.routers.payment_status.get", lambda _p: MagicMock())
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            return client.post(
                "/payments/cancel-attempt",
                headers=_auth_headers(token),
                json={"checkout_group_id": CHECKOUT_GROUP_ID},
            )

    def test_cancelled(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        response = self._post(monkeypatch, fake_client, outcome="cancelled")
        assert response.status_code == 200
        assert response.json()["result"] == "cancelled"
        # Pay-later is off: the order is gone and the buyer starts from the cart.
        assert response.json()["order_kept"] is False

    def test_cancelled_attempt_keeps_the_order_with_pay_later(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        monkeypatch.setattr(
            "app.routers.payment_status.pay_later_for_checkout", lambda _c, _g: True
        )
        response = self._post(monkeypatch, fake_client, outcome="cancelled")
        assert response.json()["order_kept"] is True

    @pytest.mark.parametrize(
        ("payment", "rail", "flag", "kept"),
        [
            ("cancelled", "mtn", True, True),
            ("cancelled", "mtn", False, False),
            ("failed", "mtn", True, False),
            # A card page that cannot open asks here where the buyer goes next.
            ("failed", "card", True, True),
            ("ussd_pushed", "card", True, True),
            ("failed", "card", False, False),
            ("success", "card", True, False),
        ],
    )
    def test_status_says_whether_the_order_is_kept(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
        payment: str,
        rail: str,
        flag: bool,
        kept: bool,
    ) -> None:
        _mock_auth(monkeypatch, CUSTOMER_A_ID)
        _seed_group(fake_client, customer_id=CUSTOMER_A_ID)
        _seed_order(fake_client, customer_id=CUSTOMER_A_ID, cod=False)
        _seed_payment(fake_client, status=payment, rail=rail)
        monkeypatch.setattr(
            "app.routers.payment_status.pay_later_for_checkout", lambda _c, _g: flag
        )
        service_wrapper = _mock_supabase(monkeypatch, fake_client)
        app = create_app()
        app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                f"/payments/status?group={CHECKOUT_GROUP_ID}", headers=_auth_headers(TOKEN_A)
            )
        assert response.status_code == 200
        assert response.json()["order_kept"] is kept

    def test_other_customer_forbidden(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        response = self._post(
            monkeypatch, fake_client, outcome="cancelled", user=CUSTOMER_B_ID, token=TOKEN_B
        )
        assert response.status_code == 403

    def test_cod_has_nothing_to_cancel(
        self, monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
    ) -> None:
        response = self._post(monkeypatch, fake_client, outcome="cancelled", cod=True)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "payment.cod_no_retry"

    @pytest.mark.parametrize(
        ("outcome", "status", "code"),
        [
            ("collected", 409, "payment.already_collected"),
            ("unverified", 503, "payment.cancel_unverified"),
            ("not_applicable", 409, "payment.nothing_to_cancel"),
        ],
    )
    def test_refusals(
        self,
        monkeypatch: pytest.MonkeyPatch,
        fake_client: FakeSupabaseClient,
        outcome: str,
        status: int,
        code: str,
    ) -> None:
        response = self._post(monkeypatch, fake_client, outcome=outcome)
        assert response.status_code == status
        assert response.json()["error"]["code"] == code
