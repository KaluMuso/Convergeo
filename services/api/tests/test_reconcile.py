"""Tests for reconciliation poller and daily Lenco-vs-ledger report."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Generator
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from app.errors import AppError
from app.logging import JsonFormatter
from app.services.db import SqlResult
from app.services.ledger.engine import LedgerAccountNotFoundError, LedgerError
from app.services.payments import reconcile as reconcile_module
from app.services.payments.base import ProviderOutcome, QueryStatusResult
from app.services.payments.lenco.client import LencoClient, LencoStrategy
from app.services.payments.lenco.reconciliation import LencoReconciliationError
from app.services.payments.reconcile import (
    DailyReportResult,
    DrainResult,
    LedgerDayRow,
    LencoAccountSnapshot,
    LencoTransactionRow,
    PollResult,
    _DrainCursor,
    _fetch_pending_webhook_events,
    build_reconciliation_diff,
    drain_pending_webhook_events,
    extract_lenco_reference,
    poll_non_terminal_payments,
    run_daily_reconciliation_report,
)
from app.services.payments.state import (
    SYSTEM_ACTOR_ID,
    PaymentStatus,
    collection_observation_from_query,
)
from app.services.payments.state import (
    apply_payment_status as state_apply_payment_status,
)
from app.services.payments.webhook_verify import (
    WEBHOOK_VERIFICATION_VERSION,
    canonical_payload_sha256,
)
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from tests.rls.conftest import (
    PgConn,
    apply_migrations,
    reset_public_schema_for_migrations,
    resolve_db_url,
    schema_ready,
)

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
CHECKOUT_GROUP_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = columns, count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, values))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("lt", column, value))
        return self

    def gt(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("gt", column, value))
        return self

    def is_(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("is", column, value))
        return self

    def order(self, column: str, *, desc: bool = False) -> FakeQuery:
        self._orders.append((column, desc))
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
            row.setdefault("id", str(uuid.uuid4()))
            row.setdefault("created_at", datetime.now(UTC).isoformat())
            self._parent.rows.append(row)
            return MagicMock(data=[row])

        if self._pending_op == "update":
            assert isinstance(self._payload, dict)
            updated: list[dict[str, Any]] = []
            for row in self._parent.rows:
                if self._row_matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return MagicMock(data=updated)

        rows = [row for row in self._parent.rows if self._row_matches(row)]
        for column, desc in reversed(self._orders):
            rows.sort(key=lambda r, c=column: str(r.get(c, "")), reverse=desc)  # type: ignore[misc]
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)

    def _row_matches(self, row: dict[str, Any]) -> bool:
        for op, column, value in self._filters:
            cell = row.get(column)
            if op == "eq" and cell != value:
                return False
            if op == "in" and cell not in set(value):
                return False
            if op == "lt" and not (str(cell) < str(value)):
                return False
            if op == "gt" and not (str(cell) > str(value)):
                return False
            if op == "is":
                if value == "null" and cell is not None:
                    return False
                if value is None and cell is not None:
                    return False
        return True


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)


class FakeSupabaseTables:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "payments": FakeTable(),
            "audit_log": FakeTable(),
            "reconciliation_reports": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        if name not in self.tables:
            self.tables[name] = FakeTable()
        return self.tables[name]

    def rpc(self, name: str, params: dict[str, Any]) -> MagicMock:
        """Unit-only atomic decision stand-in; lane_d asserts the real RPC."""
        if name == "record_collection_failure":
            payment = next(
                row for row in self.tables["payments"].rows
                if row["id"] == params["p_payment_id"]
            )
            payment["raw"]["terminal_provider_failure"] = params["p_observation"]
            return MagicMock(execute=lambda: MagicMock(data=None))
        assert name == "apply_prepaid_collection_success"
        payment = next(
            row for row in self.tables["payments"].rows
            if row["id"] == params["p_payment_id"]
        )
        observation = params["p_observation"]
        assert observation["reference"] == payment["lenco_reference"]
        assert observation["amount_ngwee"] == payment["amount_ngwee"]
        prior = payment["status"]
        if prior == "success":
            result = "duplicate"
        elif prior == "cancelled":
            result = "late_collection"
        else:
            payment["status"] = "success"
            self.tables["audit_log"].rows.append(
                {
                    "id": str(uuid.uuid4()),
                    "actor": params["p_actor_id"],
                    "action": "payment.transition",
                    "entity_type": "payment",
                    "entity_id": params["p_payment_id"],
                    "before": {"status": prior},
                    "after": {"status": "success", "note": params["p_note"]},
                }
            )
            result = "applied"
        return MagicMock(execute=lambda: MagicMock(data={
            "result": result, "from_status": prior,
        }))


class FakeServiceClient:
    def __init__(self) -> None:
        self._fake = FakeSupabaseTables()

    @property
    def client(self) -> FakeSupabaseTables:
        return self._fake


@pytest.fixture(autouse=True)
def _drain_starts_at_the_oldest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_DrainCursor, "position", None)


@pytest.fixture
def fake_service() -> FakeServiceClient:
    return FakeServiceClient()


class TestExtractReference:
    def test_parses_transfer_narration(self) -> None:
        assert extract_lenco_reference("Transfer / ord-abc-1") == "ord-abc-1"

    def test_parses_client_reference(self) -> None:
        assert extract_lenco_reference("Collection pay-test-99") == "pay-test-99"


class TestBuildReconciliationDiff:
    def test_clean_day_zero_discrepancies(self) -> None:
        diff = build_reconciliation_diff(
            lenco_balance_ngwee=500_000,
            ledger_balance_ngwee=500_000,
            lenco_rows=[
                LencoTransactionRow(
                    id="l1",
                    amount_ngwee=100_000,
                    txn_type="credit",
                    narration="Transfer / ord-match-1",
                    reference="ord-match-1",
                    datetime="2026-07-09T10:00:00Z",
                )
            ],
            ledger_rows=[
                LedgerDayRow(
                    transaction_id="t1",
                    kind="charge_received",
                    payment_id="p1",
                    lenco_reference="ord-match-1",
                    amount_ngwee=100_000,
                    created_at="2026-07-09T10:00:01Z",
                )
            ],
        )
        assert not diff.has_discrepancies
        assert diff.balance_diff_ngwee == 0
        assert diff.orphaned_lenco == ()
        assert diff.ledger_only == ()

    def test_mismatch_detection(self) -> None:
        diff = build_reconciliation_diff(
            lenco_balance_ngwee=600_000,
            ledger_balance_ngwee=500_000,
            lenco_rows=[
                LencoTransactionRow(
                    id="l-orphan",
                    amount_ngwee=50_000,
                    txn_type="credit",
                    narration="Transfer / ord-orphan",
                    reference="ord-orphan",
                    datetime="2026-07-09T11:00:00Z",
                ),
                LencoTransactionRow(
                    id="l-mismatch",
                    amount_ngwee=80_000,
                    txn_type="credit",
                    narration="Transfer / ord-mismatch",
                    reference="ord-mismatch",
                    datetime="2026-07-09T12:00:00Z",
                ),
            ],
            ledger_rows=[
                LedgerDayRow(
                    transaction_id="t-ledger-only",
                    kind="charge_received",
                    payment_id="p2",
                    lenco_reference="ord-ledger-only",
                    amount_ngwee=25_000,
                    created_at="2026-07-09T13:00:00Z",
                ),
                LedgerDayRow(
                    transaction_id="t-mismatch",
                    kind="charge_received",
                    payment_id="p3",
                    lenco_reference="ord-mismatch",
                    amount_ngwee=75_000,
                    created_at="2026-07-09T12:00:01Z",
                ),
            ],
        )
        assert diff.balance_diff_ngwee == 100_000
        assert len(diff.orphaned_lenco) == 1
        assert diff.orphaned_lenco[0]["reference"] == "ord-orphan"
        assert len(diff.ledger_only) == 1
        assert diff.ledger_only[0]["reference"] == "ord-ledger-only"
        assert len(diff.ngwee_mismatches) == 1
        assert diff.ngwee_mismatches[0]["diff_ngwee"] == 5_000


@pytest.mark.asyncio
async def test_poller_closes_webhook_gap_via_state_machine(fake_service: FakeServiceClient) -> None:
    """Stuck non-terminal payment + Lenco success → poller completes via M08-P04."""
    payment_id = str(uuid.uuid4())
    stale_at = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    fake_service.client.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": PaymentStatus.USSD_PUSHED.value,
            "lenco_reference": "ord-gap-close-1",
            "amount_ngwee": 25_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {},
            "updated_at": stale_at,
        }
    )

    async def query_status(request: Any) -> QueryStatusResult:
        assert request.reference == "ord-gap-close-1"
        return QueryStatusResult(
            reference=request.reference,
            status="successful",
            amount_major="250.00",
        )

    result = await poll_non_terminal_payments(
        fake_service,
        query_status=query_status,
        older_than_minutes=1,
    )

    assert result == PollResult(scanned=1, updated=1, unchanged=0, errors=0)
    assert fake_service.client.tables["payments"].rows[0]["status"] == PaymentStatus.SUCCESS.value
    audit_rows = fake_service.client.tables["audit_log"].rows
    assert len(audit_rows) == 1
    assert audit_rows[0]["actor"] == SYSTEM_ACTOR_ID


@pytest.mark.asyncio
async def test_poller_isolates_poison_pill_and_continues_batch(
    fake_service: FakeServiceClient,
) -> None:
    """One illegal transition must not abort the tick; healthy payments still process.

    The poison pill is an INITIATED payment for which Lenco reports ``successful``
    (no INITIATED->success edge). It is logged/skipped while the healthy
    USSD_PUSHED payments in the same batch are reconciled to SUCCESS.
    """
    stale_at = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    payments_table = fake_service.client.tables["payments"]

    poison_id = str(uuid.uuid4())
    # PAY-01: INITIATED→SUCCESS is now a legal edge (orphan settle). Poison the
    # batch via a Lenco re-query failure instead of an illegal SM transition.
    payments_table.rows.append(
        {
            "id": poison_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": PaymentStatus.USSD_PUSHED.value,
            "lenco_reference": "ord-poison-1",
            "amount_ngwee": 15_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {},
            "updated_at": stale_at,
        }
    )

    healthy_ids: list[str] = []
    for idx in range(3):
        healthy_id = str(uuid.uuid4())
        healthy_ids.append(healthy_id)
        payments_table.rows.append(
            {
                "id": healthy_id,
                "checkout_group_id": CHECKOUT_GROUP_ID,
                "status": PaymentStatus.USSD_PUSHED.value,
                "lenco_reference": f"ord-healthy-{idx}",
                "amount_ngwee": 20_000,
                "rail": "mtn",
                "provider": "lenco",
                "raw": {},
                "updated_at": stale_at,
            }
        )

    async def query_status(request: Any) -> QueryStatusResult:
        if request.reference == "ord-poison-1":
            raise RuntimeError("simulated Lenco outage for poison pill")
        return QueryStatusResult(
            reference=request.reference,
            status="successful",
            amount_major="200.00",
        )

    result = await poll_non_terminal_payments(
        fake_service,
        query_status=query_status,
        older_than_minutes=1,
    )

    # Tick did NOT abort: all 4 scanned, 3 healthy updated, 1 poison skipped as error.
    assert result == PollResult(scanned=4, updated=3, unchanged=0, errors=1)

    by_id = {row["id"]: row for row in payments_table.rows}
    # Every healthy payment was reconciled to SUCCESS.
    for healthy_id in healthy_ids:
        assert by_id[healthy_id]["status"] == PaymentStatus.SUCCESS.value
    # The poison pill was left untouched (Lenco re-query failed, no raw UPDATE).
    assert by_id[poison_id]["status"] == PaymentStatus.USSD_PUSHED.value

    # Exactly the 3 healthy transitions were audited; the skipped one wrote none.
    audit_rows = fake_service.client.tables["audit_log"].rows
    assert len(audit_rows) == 3
    audited_ids = {row["entity_id"] for row in audit_rows}
    assert audited_ids == set(healthy_ids)


@pytest.mark.asyncio
async def test_poller_retains_authoritative_not_found_without_transition(
    fake_service: FakeServiceClient,
) -> None:
    payment_id = str(uuid.uuid4())
    fake_service.client.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": PaymentStatus.USSD_PUSHED.value,
            "lenco_reference": "ord-missing-1",
            "amount_ngwee": 25_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {},
            "updated_at": (datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
        }
    )

    async def query_status(request: Any) -> QueryStatusResult:
        return QueryStatusResult(
            requested_reference=request.reference,
            outcome=ProviderOutcome.NOT_FOUND,
            raw={"error_code": "11"},
        )

    result = await poll_non_terminal_payments(
        fake_service,
        query_status=query_status,
        older_than_minutes=1,
    )

    assert result == PollResult(scanned=1, updated=0, unchanged=0, errors=1)
    assert fake_service.client.tables["payments"].rows[0]["status"] == "ussd_pushed"


@pytest.mark.asyncio
async def test_failed_adapter_observation_reaches_state_consumer(
    fake_service: FakeServiceClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP-200 FAILED evidence crosses the adapter, poller, and state boundary."""
    payment_id = str(uuid.uuid4())
    reference = "ord-failed-observation-1"
    stale_at = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    fake_service.client.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": PaymentStatus.USSD_PUSHED.value,
            "lenco_reference": reference,
            "amount_ngwee": 25_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {"provider_reference": "lenco-failed-observation-1"},
            "updated_at": stale_at,
        }
    )
    provider_body = {
        "status": True,
        "message": "collection failed",
        "data": {
            "id": "11111111-1111-1111-1111-111111111111",
            "initiatedAt": "2026-09-29T08:00:00Z",
            "completedAt": "2026-09-29T08:01:00Z",
            "amount": "250.00",
            "fee": None,
            "bearer": "merchant",
            "currency": "ZMW",
            "reference": reference,
            "lencoReference": "lenco-failed-observation-1",
            "type": "mobile-money",
            "status": "failed",
            "source": "api",
            "reasonForFailure": "declined",
            "settlementStatus": None,
            "settlement": None,
            "mobileMoneyDetails": None,
            "bankAccountDetails": None,
            "cardDetails": None,
        },
    }

    def provider(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == f"/access/v2/collections/status/{reference}"
        return httpx.Response(200, json=provider_body)

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(provider),
        base_url="https://api.lenco.co/access/v2",
    )
    strategy = LencoStrategy(
        LencoClient(
            http_client=http,
            token="controlled-http-token",
            base_url="https://api.lenco.co/access/v2",
        )
    )
    captured: dict[str, Any] = {}

    def consume_status(*args: Any, **kwargs: Any) -> Any:
        captured["observation"] = kwargs.get("observation")
        return state_apply_payment_status(*args, **kwargs)

    monkeypatch.setattr(reconcile_module, "apply_payment_status", consume_status)
    try:
        result = await poll_non_terminal_payments(
            fake_service,
            query_status=strategy.query_status,
            older_than_minutes=1,
        )
    finally:
        await http.aclose()

    expected = collection_observation_from_query(
        QueryStatusResult(
            requested_reference=reference,
            outcome=ProviderOutcome.FAILED,
            reference=reference,
            status="failed",
            amount_major="250.00",
            currency="ZMW",
            provider_reference="lenco-failed-observation-1",
            failure_reason="declined",
        ),
        source="poller",
    )
    assert captured["observation"] == expected
    assert captured["observation"]["source"] == "poller"
    assert result == PollResult(scanned=1, updated=1, unchanged=0, errors=0)
    assert fake_service.client.tables["payments"].rows[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_poller_idempotent_rerun(fake_service: FakeServiceClient) -> None:
    payment_id = str(uuid.uuid4())
    stale_at = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
    fake_service.client.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": PaymentStatus.SUCCESS.value,
            "lenco_reference": "ord-already-done",
            "amount_ngwee": 10_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {},
            "updated_at": stale_at,
        }
    )

    async def query_status(_request: Any) -> QueryStatusResult:
        return QueryStatusResult(
            reference="ord-already-done",
            status="successful",
            amount_major="100.00",
        )

    first = await poll_non_terminal_payments(
        fake_service,
        query_status=query_status,
        older_than_minutes=1,
    )
    second = await poll_non_terminal_payments(
        fake_service,
        query_status=query_status,
        older_than_minutes=1,
    )
    assert first.scanned == 0
    assert second.scanned == 0
    assert len(fake_service.client.tables["audit_log"].rows) == 0


@pytest.mark.asyncio
async def test_daily_report_idempotent_rerun(fake_service: FakeServiceClient) -> None:
    report_date = date(2026, 7, 9)

    async def fetch_account() -> LencoAccountSnapshot:
        return LencoAccountSnapshot(
            account_id="acc-1",
            available_balance_ngwee=100_000,
            ledger_balance_ngwee=100_000,
        )

    async def fetch_transactions(**_kwargs: Any) -> list[LencoTransactionRow]:
        return []

    with (
        patch(
            "app.services.payments.reconcile.fetch_ledger_platform_cash_balance_ngwee",
            return_value=100_000,
        ),
        patch(
            "app.services.payments.reconcile.fetch_ledger_day_rows",
            return_value=[],
        ),
        patch(
            "app.services.payments.reconcile.build_release_accounting_day_totals",
            return_value={
                "gross_collected_ngwee": 0,
                "commission_captured_ngwee": 0,
                "vendor_released_ngwee": 0,
            },
        ),
    ):
        first: DailyReportResult = await run_daily_reconciliation_report(
            fake_service,
            report_date=report_date,
            fetch_account=fetch_account,
            fetch_transactions=fetch_transactions,
        )
        second: DailyReportResult = await run_daily_reconciliation_report(
            fake_service,
            report_date=report_date,
            fetch_account=fetch_account,
            fetch_transactions=fetch_transactions,
        )

    assert first.created is True
    assert first.clean is True
    assert second.created is False
    assert second.report_id == first.report_id
    assert len(fake_service.client.tables["reconciliation_reports"].rows) == 1


@pytest.mark.asyncio
async def test_daily_report_flags_injected_mismatch(fake_service: FakeServiceClient) -> None:
    report_date = date(2026, 7, 8)

    async def fetch_account() -> LencoAccountSnapshot:
        return LencoAccountSnapshot(
            account_id="acc-1",
            available_balance_ngwee=200_000,
            ledger_balance_ngwee=200_000,
        )

    async def fetch_transactions(**_kwargs: Any) -> list[LencoTransactionRow]:
        return [
            LencoTransactionRow(
                id="l-orphan",
                amount_ngwee=50_000,
                txn_type="credit",
                narration="Transfer / ord-orphan",
                reference="ord-orphan",
                datetime="2026-07-08T09:00:00Z",
            )
        ]

    with (
        patch(
            "app.services.payments.reconcile.fetch_ledger_platform_cash_balance_ngwee",
            return_value=100_000,
        ),
        patch(
            "app.services.payments.reconcile.fetch_ledger_day_rows",
            return_value=[
                LedgerDayRow(
                    transaction_id="t-only",
                    kind="charge_received",
                    payment_id="p-only",
                    lenco_reference="ord-ledger-only",
                    amount_ngwee=30_000,
                    created_at="2026-07-08T10:00:00Z",
                )
            ],
        ),
        patch(
            "app.services.payments.reconcile.build_release_accounting_day_totals",
            return_value={
                "gross_collected_ngwee": 0,
                "commission_captured_ngwee": 0,
                "vendor_released_ngwee": 0,
            },
        ),
    ):
        result = await run_daily_reconciliation_report(
            fake_service,
            report_date=report_date,
            fetch_account=fetch_account,
            fetch_transactions=fetch_transactions,
        )

    assert result.clean is False
    assert result.discrepancies["balance_diff_ngwee"] == 100_000
    assert len(result.discrepancies["orphaned_lenco"]) == 1
    assert len(result.discrepancies["ledger_only"]) == 1


def test_daily_report_zero_row_postgrest_response_is_absent() -> None:
    service = MagicMock()
    query = service.client.table.return_value.select.return_value.eq.return_value.maybe_single
    query.return_value.execute.return_value = None

    assert reconcile_module._load_existing_report(service, date(2026, 10, 5)) is None


@dataclass(frozen=True)
class DailyReportHarness:
    client: TestClient
    service: FakeServiceClient
    sql: MagicMock
    ledger_rows: MagicMock
    release_totals: MagicMock
    persist: MagicMock
    fetch_account: AsyncMock
    fetch_transactions: AsyncMock


@pytest.fixture
def daily_report_harness(
    client: TestClient,
    fake_service: FakeServiceClient,
    monkeypatch: pytest.MonkeyPatch,
) -> DailyReportHarness:
    from app.routers import internal_reconciliation
    from app.services.payments import reconcile

    sql = MagicMock(return_value=SqlResult(ok=True, rows=[]))
    ledger_rows = MagicMock(return_value=[])
    release_totals = MagicMock(
        return_value={
            "gross_collected_ngwee": 0,
            "commission_captured_ngwee": 0,
            "vendor_released_ngwee": 0,
        }
    )
    persist = MagicMock(wraps=reconcile._persist_report)
    fetch_account = AsyncMock(
        return_value=LencoAccountSnapshot(
            account_id="mock-account",
            available_balance_ngwee=0,
            ledger_balance_ngwee=0,
        )
    )
    fetch_transactions = AsyncMock(return_value=[])

    def get_service() -> Generator[FakeServiceClient, None, None]:
        yield fake_service

    async def run_report(service: FakeServiceClient) -> DailyReportResult:
        return await run_daily_reconciliation_report(
            service,
            report_date=date(2026, 10, 10),
            fetch_account=fetch_account,
            fetch_transactions=fetch_transactions,
        )

    monkeypatch.setenv("INTERNAL_RECONCILIATION_TOKEN", "dev-internal-reconciliation")
    monkeypatch.setattr("app.deps.get_supabase_client", get_service)
    monkeypatch.setattr("app.services.ledger.engine.run_sql_script", sql)
    monkeypatch.setattr(reconcile, "fetch_ledger_day_rows", ledger_rows)
    monkeypatch.setattr(reconcile, "build_release_accounting_day_totals", release_totals)
    monkeypatch.setattr(reconcile, "_persist_report", persist)
    monkeypatch.setattr(internal_reconciliation, "run_daily_reconciliation_report", run_report)
    return DailyReportHarness(
        client=client,
        service=fake_service,
        sql=sql,
        ledger_rows=ledger_rows,
        release_totals=release_totals,
        persist=persist,
        fetch_account=fetch_account,
        fetch_transactions=fetch_transactions,
    )


class TestDailyReportLedgerAvailability:
    def test_missing_account_logs_one_sanitized_correlated_error(
        self,
        daily_report_harness: DailyReportHarness,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        sentinel = "SENTINEL_SECRET_account_SQL_credential"
        monkeypatch.setattr(
            "app.routers.internal_reconciliation.run_daily_reconciliation_report",
            AsyncMock(side_effect=LedgerAccountNotFoundError(sentinel)),
        )
        request_id = str(uuid.uuid4())
        with caplog.at_level(logging.ERROR):
            response = daily_report_harness.client.post(
                "/internal/reconciliation/daily-report",
                headers={
                    "X-Internal-Token": "dev-internal-reconciliation",
                    "X-Request-ID": request_id,
                },
            )

        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ledger_account_unavailable"
        assert response.json()["error"]["request_id"] == request_id
        assert response.headers["X-Request-ID"] == request_id
        assert sentinel not in response.text
        errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
        assert len(errors) == 1
        record = errors[0]
        assert record.name == "app.routers.internal_reconciliation"
        assert record.exc_info is None
        formatted = [JsonFormatter().format(record) for record in caplog.records]
        assert all(sentinel not in line for line in formatted)
        event = json.loads(JsonFormatter().format(record))
        assert event["message"] == "reconciliation_daily_report_failed"
        assert event["request_id"] == request_id
        assert event["path"] == "/internal/reconciliation/daily-report"
        assert event["failure_kind"] == "ledger_account_unavailable"
        assert event["status_code"] == 503
        assert "exc_info" not in event
        daily_report_harness.persist.assert_not_called()

    @pytest.mark.parametrize(
        ("upstream", "code"),
        [(401, "lenco_auth_rejected"), (403, "lenco_auth_rejected"), (500, "lenco_unavailable")],
    )
    def test_lenco_rejection_is_a_clear_502_not_unhandled_500(
        self,
        daily_report_harness: DailyReportHarness,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        upstream: int,
        code: str,
    ) -> None:
        sentinel = "SENTINEL_LENCO_KEY"
        monkeypatch.setattr(
            "app.routers.internal_reconciliation.run_daily_reconciliation_report",
            AsyncMock(
                side_effect=LencoReconciliationError(
                    f"Lenco GET /accounts failed: {sentinel}", upstream_status=upstream
                )
            ),
        )
        with caplog.at_level(logging.ERROR):
            response = daily_report_harness.client.post(
                "/internal/reconciliation/daily-report",
                headers={"X-Internal-Token": "dev-internal-reconciliation"},
            )

        assert response.status_code == 502
        body = response.json()["error"]
        assert body["code"] == code
        assert body["details"] == {"upstream_status": upstream}
        assert sentinel not in response.text
        errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
        assert len(errors) == 1
        event = json.loads(JsonFormatter().format(errors[0]))
        assert event["failure_kind"] == code
        assert sentinel not in json.dumps(event)
        daily_report_harness.persist.assert_not_called()

    def test_openapi_documents_sanitized_503_contract(self) -> None:
        from app.routers.internal_reconciliation import router

        app = FastAPI()
        app.include_router(router)
        operation = app.openapi()["paths"]["/internal/reconciliation/daily-report"]["post"]
        response = operation["responses"]["503"]
        assert "without repairing the account or creating a report" in response["description"]
        assert response["headers"]["X-Request-ID"]["schema"]["type"] == "string"
        content = response["content"]["application/json"]
        schema = content["schema"]
        assert schema["type"] == "object"
        assert schema["required"] == ["error"]
        error = schema["properties"]["error"]
        assert error["type"] == "object"
        assert set(error["required"]) == {"code", "message", "details", "request_id"}
        assert error["properties"] == {
            "code": {"type": "string"},
            "message": {"type": "string"},
            "details": {"type": "object"},
            "request_id": {"type": "string"},
        }
        assert content["example"] == {
            "error": {
                "code": "ledger_account_unavailable",
                "message": "Ledger account required for reconciliation is unavailable",
                "details": {},
                "request_id": "00000000-0000-0000-0000-000000000001",
            }
        }

    def test_missing_account_returns_sanitized_503_without_writes(
        self, daily_report_harness: DailyReportHarness
    ) -> None:
        harness = daily_report_harness
        before = {
            name: deepcopy(table.rows) for name, table in harness.service.client.tables.items()
        }
        request_id = str(uuid.uuid4())
        response = harness.client.post(
            "/internal/reconciliation/daily-report",
            headers={
                "X-Internal-Token": "dev-internal-reconciliation",
                "X-Request-ID": request_id,
            },
        )

        assert response.status_code == 503
        assert response.headers["X-Request-ID"] == request_id
        assert response.json() == {
            "error": {
                "code": "ledger_account_unavailable",
                "message": "Ledger account required for reconciliation is unavailable",
                "details": {},
                "request_id": request_id,
            }
        }
        harness.sql.assert_called_once()
        lookup_sql = harness.sql.call_args.args[0]
        assert lookup_sql.lstrip().startswith("SELECT id::text")
        assert "kind = 'platform_cash'" in lookup_sql
        assert "vendor_id IS NULL" in lookup_sql
        harness.ledger_rows.assert_not_called()
        harness.release_totals.assert_not_called()
        harness.persist.assert_not_called()
        assert {name: table.rows for name, table in harness.service.client.tables.items()} == before

    @pytest.mark.asyncio
    async def test_missing_account_retains_exception_cause(
        self, daily_report_harness: DailyReportHarness
    ) -> None:
        from app.routers.internal_reconciliation import reconciliation_daily_report

        request = Request(
            {"type": "http", "path": "/internal/reconciliation/daily-report", "headers": []}
        )
        request.state.request_id = str(uuid.uuid4())
        with pytest.raises(AppError) as raised:
            await reconciliation_daily_report(request)

        assert raised.value.code == "ledger_account_unavailable"
        assert raised.value.http_status == 503
        assert isinstance(raised.value.__cause__, LedgerAccountNotFoundError)
        daily_report_harness.persist.assert_not_called()

    @pytest.mark.parametrize("failure_stage", ["lookup", "balance"])
    def test_unsuccessful_sql_is_not_reported_as_missing_account(
        self, daily_report_harness: DailyReportHarness, failure_stage: str
    ) -> None:
        harness = daily_report_harness
        failed = SqlResult(ok=False, rows=[], error="synthetic SQL failure")
        harness.sql.side_effect = (
            [failed]
            if failure_stage == "lookup"
            else [SqlResult(ok=True, rows=[CUSTOMER_ID]), failed]
        )
        before = {
            name: deepcopy(table.rows) for name, table in harness.service.client.tables.items()
        }
        response = harness.client.post(
            "/internal/reconciliation/daily-report",
            headers={"X-Internal-Token": "dev-internal-reconciliation"},
        )

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert "synthetic SQL failure" not in response.text
        harness.ledger_rows.assert_not_called()
        harness.release_totals.assert_not_called()
        harness.persist.assert_not_called()
        assert {name: table.rows for name, table in harness.service.client.tables.items()} == before

    def test_existing_account_zero_balance_succeeds_and_rerun_is_idempotent(
        self, daily_report_harness: DailyReportHarness
    ) -> None:
        harness = daily_report_harness
        harness.sql.side_effect = [
            SqlResult(ok=True, rows=[CUSTOMER_ID]),
            SqlResult(ok=True, rows=["0"]),
        ]
        headers = {"X-Internal-Token": "dev-internal-reconciliation"}
        first = harness.client.post("/internal/reconciliation/daily-report", headers=headers)
        second = harness.client.post("/internal/reconciliation/daily-report", headers=headers)

        assert first.status_code == second.status_code == 200
        first_body = first.json()
        second_body = second.json()
        assert first_body["created"] is True
        assert second_body["created"] is False
        assert first_body["report_id"] == second_body["report_id"]
        assert first_body["clean"] is True
        assert first_body["summary"]["ledger_platform_cash_ngwee"] == 0
        assert first_body["discrepancies"]["balance_diff_ngwee"] == 0
        assert len(harness.service.client.tables["reconciliation_reports"].rows) == 1
        assert harness.service.client.tables["payments"].rows == []
        assert harness.service.client.tables["audit_log"].rows == []
        assert harness.sql.call_count == 2
        assert all(
            call.args[0].lstrip().startswith("SELECT") for call in harness.sql.call_args_list
        )
        harness.fetch_account.assert_awaited_once()
        harness.fetch_transactions.assert_awaited_once()
        harness.persist.assert_called_once()

    @pytest.mark.parametrize(
        "failure", [LedgerError("synthetic ledger error"), ValueError("bad data")]
    )
    def test_other_service_errors_are_not_caught(
        self,
        daily_report_harness: DailyReportHarness,
        monkeypatch: pytest.MonkeyPatch,
        failure: Exception,
    ) -> None:
        monkeypatch.setattr(
            "app.routers.internal_reconciliation.run_daily_reconciliation_report",
            AsyncMock(side_effect=failure),
        )
        response = daily_report_harness.client.post(
            "/internal/reconciliation/daily-report",
            headers={"X-Internal-Token": "dev-internal-reconciliation"},
        )

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        daily_report_harness.persist.assert_not_called()


class TestInternalReconciliationRouter:
    def test_poll_tick_requires_internal_token(self, client: Any) -> None:
        denied = client.post("/internal/reconciliation/poll-tick")
        assert denied.status_code == 401

        with patch(
            "app.routers.internal_reconciliation.poll_non_terminal_payments",
            new_callable=AsyncMock,
            return_value=PollResult(scanned=0, updated=0, unchanged=0, errors=0),
        ):
            ok = client.post(
                "/internal/reconciliation/poll-tick",
                headers={"X-Internal-Token": "dev-internal-reconciliation"},
            )
        assert ok.status_code == 200
        assert ok.json() == {
            "scanned": 0,
            "updated": 0,
            "unchanged": 0,
            "errors": 0,
        }

    def test_daily_report_requires_internal_token(self, client: Any) -> None:
        denied = client.post("/internal/reconciliation/daily-report")
        assert denied.status_code == 401

    def test_daily_report_failure_correlates_safe_response_and_exception_log(
        self, client: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        request_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        with (
            patch("app.deps.get_supabase_client", return_value=iter([object()])),
            patch(
                "app.routers.internal_reconciliation.run_daily_reconciliation_report",
                new=AsyncMock(side_effect=RuntimeError("SQL credential business payload")),
            ),
            caplog.at_level("WARNING"),
        ):
            response = client.post(
                "/internal/reconciliation/daily-report",
                headers={
                    "X-Internal-Token": "dev-internal-reconciliation",
                    "X-Request-ID": request_id,
                },
            )

        assert response.status_code == 500
        assert response.headers["X-Request-ID"] == request_id
        assert response.json() == {
            "error": {
                "code": "internal_error",
                "message": "An unexpected error occurred",
                "details": {},
                "request_id": request_id,
            }
        }
        assert "SQL credential business payload" not in response.text
        errors = [
            record
            for record in caplog.records
            if record.name == "app.errors" and record.getMessage() == "Unhandled exception"
        ]
        assert len(errors) == 1
        fields = vars(errors[0])
        assert fields["request_id"] == request_id
        assert fields["path"] == "/internal/reconciliation/daily-report"
        assert errors[0].exc_info is None
        assert fields["exception_type"] == "builtins.RuntimeError"
        assert fields["exception_frames"]
        assert any("internal_reconciliation.py" in frame for frame in fields["exception_frames"])
        log = json.loads(JsonFormatter().format(errors[0]))
        assert log["request_id"] == request_id
        assert log["path"] == "/internal/reconciliation/daily-report"
        assert log["exception_type"] == "builtins.RuntimeError"
        assert log["exception_frames"] == fields["exception_frames"]
        assert "SQL credential business payload" not in json.dumps(log)
        assert "SQL credential business payload" not in caplog.text


@pytest.fixture(scope="module")
def db() -> Generator[PgConn, None, None]:
    import shutil

    if shutil.which("psql") is None:
        pytest.skip("psql not available")
    url = resolve_db_url()
    conn = PgConn(url)
    if not conn.run("SELECT 1").ok:
        pytest.skip(f"Postgres not reachable at {url}")
    if not schema_ready(conn):
        reset_public_schema_for_migrations(conn)
        apply_migrations(conn)
    yield conn


class TestMigration0018:
    def test_migration_replays_clean(self, db: PgConn) -> None:
        report_date = (
            date(2000, 1, 1) + timedelta(days=uuid.uuid4().int % 1_000_000)
        ).isoformat()
        discrepancies = (
            '{"balance_diff_ngwee": 0, "orphaned_lenco": [], '
            '"ledger_only": [], "ngwee_mismatches": []}'
        )
        result = db.run(
            f"""
            INSERT INTO public.reconciliation_reports (report_date, summary, discrepancies)
            VALUES (
              '{report_date}',
              '{{"clean": true}}'::jsonb,
              '{discrepancies}'::jsonb
            )
            RETURNING id::text;
            """
        )
        assert result.ok, result.error

        dup = db.run(
            f"""
            INSERT INTO public.reconciliation_reports (report_date, summary, discrepancies)
            VALUES ('{report_date}', '{{}}'::jsonb, '{{}}'::jsonb);
            """
        )
        assert not dup.ok

    def test_db_ts_includes_reconciliation_reports(self) -> None:
        from pathlib import Path

        db_ts = Path(__file__).resolve().parents[3] / "packages" / "types" / "src" / "db.ts"
        content = db_ts.read_text(encoding="utf-8")
        assert "reconciliation_reports" in content
        assert "report_date" in content
        assert "discrepancies" in content


# --- Webhook drain (MoMo/USSD fast-path confirmation) ------------------------


def _seed_payment(
    fake_service: FakeServiceClient,
    *,
    payment_id: str,
    reference: str,
    status: PaymentStatus,
) -> None:
    fake_service.client.tables["payments"].rows.append(
        {
            "id": payment_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": status.value,
            "lenco_reference": reference,
            "amount_ngwee": 25_000,
            "rail": "mtn",
            "provider": "lenco",
            "raw": {},
        }
    )


def _seed_webhook(
    fake_service: FakeServiceClient,
    *,
    event_id: str,
    event: str,
    reference: str,
    status: str,
    created_at: str,
    processed_at: str | None = None,
) -> str:
    row_id = str(uuid.uuid4())
    raw = {
        "event": event,
        "data": {
            "id": event_id,
            "reference": reference,
            "status": status,
            "amount": "250.00",
            "currency": "ZMW",
        },
    }
    fake_service.client.table("webhook_events").rows.append(
        {
            "id": row_id,
            "provider": "lenco",
            "event_id": event_id,
            "signature_valid": True,
            "verification_version": WEBHOOK_VERIFICATION_VERSION,
            "payload_sha256": canonical_payload_sha256(raw),
            "verified_at": created_at,
            "processed_at": processed_at,
            "created_at": created_at,
            "raw": raw,
        }
    )
    return row_id


def test_webhook_drain_applies_stored_success_webhook(fake_service: FakeServiceClient) -> None:
    """A stored collection.successful webhook confirms the USSD payment on drain."""
    payment_id = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=payment_id,
        reference="ord-drain-1",
        status=PaymentStatus.USSD_PUSHED,
    )
    webhook_id = _seed_webhook(
        fake_service,
        event_id="evt-drain-1",
        event="collection.successful",
        reference="ord-drain-1",
        status="successful",
        created_at="2026-07-15T10:00:00Z",
    )

    result = drain_pending_webhook_events(fake_service)

    assert result == DrainResult(scanned=1, applied=1, skipped=0, errors=0)
    payments = {row["id"]: row for row in fake_service.client.tables["payments"].rows}
    assert payments[payment_id]["status"] == PaymentStatus.SUCCESS.value
    webhooks = {row["id"]: row for row in fake_service.client.tables["webhook_events"].rows}
    assert webhooks[webhook_id]["processed_at"] is not None
    audit_rows = fake_service.client.tables["audit_log"].rows
    assert len(audit_rows) == 1
    assert audit_rows[0]["actor"] == SYSTEM_ACTOR_ID


def test_webhook_drain_ignores_already_processed_rows(fake_service: FakeServiceClient) -> None:
    """Rows with processed_at set are filtered out server-side — never re-scanned."""
    payment_id = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=payment_id,
        reference="ord-drain-done",
        status=PaymentStatus.USSD_PUSHED,
    )
    _seed_webhook(
        fake_service,
        event_id="evt-done",
        event="collection.successful",
        reference="ord-drain-done",
        status="successful",
        created_at="2026-07-15T09:00:00Z",
        processed_at="2026-07-15T09:00:05Z",
    )

    result = drain_pending_webhook_events(fake_service)

    assert result == DrainResult(scanned=0, applied=0, skipped=0, errors=0)
    payments = {row["id"]: row for row in fake_service.client.tables["payments"].rows}
    assert payments[payment_id]["status"] == PaymentStatus.USSD_PUSHED.value


def test_webhook_drain_marks_unmatched_reference_and_is_idempotent(
    fake_service: FakeServiceClient,
) -> None:
    """A webhook for an unknown payment is marked processed (skipped), not re-scanned."""
    _seed_webhook(
        fake_service,
        event_id="evt-orphan",
        event="collection.successful",
        reference="ord-no-such-payment",
        status="successful",
        created_at="2026-07-15T10:00:00Z",
    )

    first = drain_pending_webhook_events(fake_service)
    second = drain_pending_webhook_events(fake_service)

    assert first == DrainResult(scanned=1, applied=0, skipped=1, errors=0)
    assert second == DrainResult(scanned=0, applied=0, skipped=0, errors=0)


def test_webhook_drain_isolates_anomaly_and_continues_batch(
    fake_service: FakeServiceClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A poison webhook is logged/skipped; healthy ones still apply.

    PAY-01 made INITIATED→FAILED legal, so the anomaly is simulated by forcing
    ``apply_payment_status`` to raise for one reference. The batch must not abort;
    the poison webhook stays unprocessed and the healthy SUCCESS still applies.
    """
    poison_payment = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=poison_payment,
        reference="ord-anomaly",
        status=PaymentStatus.USSD_PUSHED,
    )
    poison_webhook = _seed_webhook(
        fake_service,
        event_id="evt-anomaly",
        event="collection.failed",
        reference="ord-anomaly",
        status="failed",
        created_at="2026-07-15T10:00:00Z",
    )

    healthy_payment = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=healthy_payment,
        reference="ord-healthy",
        status=PaymentStatus.USSD_PUSHED,
    )
    healthy_webhook = _seed_webhook(
        fake_service,
        event_id="evt-healthy",
        event="collection.successful",
        reference="ord-healthy",
        status="successful",
        created_at="2026-07-15T10:00:01Z",
    )

    from app.services.payments import state as payment_state
    from app.services.payments.state import PaymentTransitionError

    real_apply = payment_state.apply_payment_status

    def _apply_with_poison(*args: Any, **kwargs: Any) -> Any:
        payment_id = kwargs.get("payment_id") or (args[1] if len(args) > 1 else None)
        if payment_id == poison_payment:
            raise PaymentTransitionError(
                "simulated illegal transition",
                from_status="ussd_pushed",
                event="failed",
            )
        return real_apply(*args, **kwargs)

    # process_webhook_event lives in state and calls apply_payment_status there.
    monkeypatch.setattr(payment_state, "apply_payment_status", _apply_with_poison)

    result = drain_pending_webhook_events(fake_service)

    assert result == DrainResult(scanned=2, applied=1, skipped=0, errors=1)
    payments = {row["id"]: row for row in fake_service.client.tables["payments"].rows}
    assert payments[healthy_payment]["status"] == PaymentStatus.SUCCESS.value
    assert payments[poison_payment]["status"] == PaymentStatus.USSD_PUSHED.value
    webhooks = {row["id"]: row for row in fake_service.client.tables["webhook_events"].rows}
    # Healthy row processed; anomalous row left for the poller / admin visibility.
    assert webhooks[healthy_webhook]["processed_at"] is not None
    assert webhooks[poison_webhook]["processed_at"] is None


def test_webhook_drain_reaches_new_events_behind_a_full_batch_of_stuck_ones(
    fake_service: FakeServiceClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Old rows that can never be applied must not hide a new confirmation."""
    stuck_payment = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=stuck_payment,
        reference="ord-stuck",
        status=PaymentStatus.USSD_PUSHED,
    )
    stuck = [
        _seed_webhook(
            fake_service,
            event_id=f"evt-stuck-{index}",
            event="collection.successful",
            reference="ord-stuck",
            status="successful",
            created_at=f"2026-07-15T09:00:0{index}Z",
        )
        for index in range(3)
    ]
    for row in fake_service.client.tables["webhook_events"].rows:
        # Signed, but for another amount: held for review, never applied.
        row["raw"]["data"]["amount"] = "1.00"
        row["payload_sha256"] = canonical_payload_sha256(row["raw"])

    new_payment = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=new_payment,
        reference="ord-new",
        status=PaymentStatus.USSD_PUSHED,
    )
    new_event = _seed_webhook(
        fake_service,
        event_id="evt-new",
        event="collection.successful",
        reference="ord-new",
        status="successful",
        created_at="2026-07-15T10:00:00Z",
    )

    result = drain_pending_webhook_events(fake_service, limit=3)

    assert result == DrainResult(scanned=4, applied=1, skipped=0, errors=3)
    payments = {row["id"]: row for row in fake_service.client.tables["payments"].rows}
    assert payments[new_payment]["status"] == PaymentStatus.SUCCESS.value
    assert payments[stuck_payment]["status"] == PaymentStatus.USSD_PUSHED.value
    webhooks = {row["id"]: row for row in fake_service.client.tables["webhook_events"].rows}
    assert webhooks[new_event]["processed_at"] is not None
    assert all(webhooks[row_id]["processed_at"] is None for row_id in stuck)
    assert "webhook drain backlog" in caplog.text


def test_webhook_drain_finishes_an_event_whose_mark_was_lost(
    fake_service: FakeServiceClient,
) -> None:
    """The payment was settled but the row was never marked: settle once, mark now."""
    payment_id = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=payment_id,
        reference="ord-lost-mark",
        status=PaymentStatus.USSD_PUSHED,
    )
    webhook_id = _seed_webhook(
        fake_service,
        event_id="evt-lost-mark",
        event="collection.successful",
        reference="ord-lost-mark",
        status="successful",
        created_at="2026-07-15T10:00:00Z",
    )
    drain_pending_webhook_events(fake_service)
    events = {row["id"]: row for row in fake_service.client.tables["webhook_events"].rows}
    events[webhook_id]["processed_at"] = None

    result = drain_pending_webhook_events(fake_service)

    assert result == DrainResult(scanned=1, applied=0, skipped=1, errors=0)
    assert events[webhook_id]["processed_at"] is not None
    assert len(fake_service.client.tables["audit_log"].rows) == 1


def _seed_stuck(service: FakeServiceClient, name: str, count: int, created_at: str) -> list[str]:
    """Signed confirmations for another amount: held for review, never applied."""
    ids = [
        _seed_webhook(
            service,
            event_id=f"evt-{name}-{index}",
            event="collection.successful",
            reference="ord-stuck",
            status="successful",
            created_at=created_at.format(index=index),
        )
        for index in range(count)
    ]
    for row in service.client.tables["webhook_events"].rows:
        if row["id"] in ids:
            row["raw"]["data"]["amount"] = "1.00"
            row["payload_sha256"] = canonical_payload_sha256(row["raw"])
    return ids


def test_webhook_drain_reaches_an_event_stuck_between_two_full_ends(
    fake_service: FakeServiceClient,
) -> None:
    """200 stuck, one real confirmation, then 50 stuck: the default sizes hide it at first."""
    _seed_payment(
        fake_service,
        payment_id=str(uuid.uuid4()),
        reference="ord-stuck",
        status=PaymentStatus.USSD_PUSHED,
    )
    _seed_stuck(fake_service, "old", 200, "2026-07-15T09:{index:03d}Z")
    payment_id = str(uuid.uuid4())
    _seed_payment(
        fake_service,
        payment_id=payment_id,
        reference="ord-middle",
        status=PaymentStatus.USSD_PUSHED,
    )
    middle = _seed_webhook(
        fake_service,
        event_id="evt-middle",
        event="collection.successful",
        reference="ord-middle",
        status="successful",
        created_at="2026-07-15T10:00Z",
    )
    _seed_stuck(fake_service, "new", 50, "2026-07-15T11:{index:03d}Z")

    first = drain_pending_webhook_events(fake_service)
    assert (first.scanned, first.applied) == (250, 0)
    second = drain_pending_webhook_events(fake_service)
    assert second.applied == 1
    payments = {row["id"]: row for row in fake_service.client.tables["payments"].rows}
    assert payments[payment_id]["status"] == PaymentStatus.SUCCESS.value
    webhooks = {row["id"]: row for row in fake_service.client.tables["webhook_events"].rows}
    assert webhooks[middle]["processed_at"] is not None
    # Applied once, however often the drain goes round.
    assert drain_pending_webhook_events(fake_service).applied == 0
    assert drain_pending_webhook_events(fake_service).applied == 0


@pytest.mark.parametrize("created_at", ["2026-07-15T09:{index:03d}Z", "2026-07-15T09:00Z"])
def test_webhook_drain_gives_every_stuck_event_its_turn(
    fake_service: FakeServiceClient, monkeypatch: pytest.MonkeyPatch, created_at: str
) -> None:
    """Also when they all arrived at the same moment."""
    monkeypatch.setattr("app.services.payments.reconcile.WEBHOOK_DRAIN_NEWEST_LIMIT", 0)
    ids = _seed_stuck(fake_service, "stuck", 10, created_at)
    runs = [
        [str(row["id"]) for row in _fetch_pending_webhook_events(fake_service, limit=4)]
        for _ in range(5)
    ]
    assert all(len(set(run)) == 4 for run in runs)
    # Five runs of four are exactly two rounds over the ten events.
    seen = [row_id for run in runs for row_id in run]
    assert sorted(seen) == sorted(ids * 2)


def test_webhook_drain_starts_over_once_the_backlog_is_gone(
    fake_service: FakeServiceClient,
) -> None:
    ids = _seed_stuck(fake_service, "stuck", 5, "2026-07-15T09:{index:03d}Z")
    _fetch_pending_webhook_events(fake_service, limit=4)
    for row in fake_service.client.tables["webhook_events"].rows[1:4]:
        row["processed_at"] = "2026-07-15T12:00Z"
    rows = _fetch_pending_webhook_events(fake_service, limit=4)
    assert [row["id"] for row in rows] == [ids[0], ids[4]]
    assert _DrainCursor.position is None
