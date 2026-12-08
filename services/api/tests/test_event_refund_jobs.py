"""EVT-CANCELLATION-REFUND-JOBS — durable organiser-cancel refund orchestration."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.services.db import SqlResult
from app.services.events.refund_jobs import (
    MAX_JOB_ATTEMPTS,
    SOURCE_KEY_V1,
    SOURCE_ORGANISER_CANCEL,
    EventRefundJobProcessResult,
    compute_job_retry_backoff_seconds,
    enqueue_organiser_cancel_refund_job,
    load_customer_refund_destination,
    order_ticket_refund_amount_ngwee,
    process_event_refund_job,
    sweep_event_refund_jobs,
    sync_event_refund_job_for_refund,
)
from app.services.identity import AuthLookupError
from app.services.refunds.execute import RefundExecutionResult, RefundPhase

EVENT_ID = "e9000000-0000-0000-0000-000000000001"
ORDER_ID = "e9000000-0000-0000-0000-0000000000b1"
CUSTOMER_ID = "e9000000-0000-0000-0000-0000000000e1"
JOB_ID = "e9000000-0000-4000-8000-0000000000a1"
REFUND_ID = "e9000000-0000-4000-8000-0000000000b2"
PAYOUT_ID = "e9000000-0000-4000-8000-0000000000c3"
GROUP_ID = "e9000000-0000-0000-0000-0000000000d1"


@pytest.fixture(autouse=True)
def _payouts_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """These refund-path tests exercise behaviour with payouts ON (unchanged).

    The payouts-OFF refusal is covered by tests/test_refund_payout_guard.py.
    """
    monkeypatch.setenv("PAYOUTS_ENABLED", "true")


@pytest.fixture(autouse=True)
def _no_advance_recovery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit fakes have no ledger; advance recovery is covered in
    tests/test_event_advance_policy.py against a real database."""
    monkeypatch.setattr(
        "app.services.events.refund_jobs._recover_advance_for_job", lambda _job: None
    )


@dataclass
class FakeSqlState:
    jobs: dict[str, dict[str, str]] = field(default_factory=dict)
    refunds: dict[str, str] = field(default_factory=dict)
    inserted_jobs: set[tuple[str, str, str, str]] = field(default_factory=set)
    ticket_amount: int = 25_000

    def run(self, script: str) -> SqlResult:
        normalized = " ".join(script.split())
        if "INSERT INTO public.event_refund_jobs" in normalized:
            key = (EVENT_ID, ORDER_ID, SOURCE_ORGANISER_CANCEL, SOURCE_KEY_V1)
            if key in self.inserted_jobs:
                return SqlResult(ok=True, rows=[])
            self.inserted_jobs.add(key)
            self.jobs[JOB_ID] = {
                "id": JOB_ID,
                "event_id": EVENT_ID,
                "order_id": ORDER_ID,
                "customer_id": CUSTOMER_ID,
                "source": SOURCE_ORGANISER_CANCEL,
                "source_key": SOURCE_KEY_V1,
                "amount_ngwee": str(self.ticket_amount),
                "status": "queued",
                "refund_id": "",
                "payout_id": "",
                "attempts": "0",
                "next_retry_at": "",
                "last_error": "",
            }
            return SqlResult(ok=True, rows=[JOB_ID])

        if "ticket refund amount query" in script or (
            "order_items oi" in normalized and "item_kind = 'ticket'" in normalized
        ):
            return SqlResult(ok=True, rows=[str(self.ticket_amount)])

        if normalized.startswith(
            "SELECT id::text, status FROM public.event_refund_jobs WHERE refund_id"
        ):
            for linked_job in self.jobs.values():
                if linked_job.get("refund_id") == REFUND_ID:
                    return SqlResult(ok=True, rows=[f"{linked_job['id']}|{linked_job['status']}"])
            return SqlResult(ok=True, rows=[])

        if normalized.startswith("SELECT status FROM public.refunds WHERE id"):
            status = self.refunds.get(REFUND_ID, "awaiting_payout")
            return SqlResult(ok=True, rows=[status])

        if "stale_processing_recovered" in normalized:
            # #1243 stale-processing recovery: nothing is stale in these fixtures.
            return SqlResult(ok=True, rows=[])

        if (
            "UPDATE public.event_refund_jobs" in normalized
            and "status = 'processing'" in normalized
        ):
            job = self.jobs.get(JOB_ID)
            if job is not None and job["status"] == "queued":
                job["status"] = "processing"
                job["attempts"] = str(int(job["attempts"]) + 1)
                return SqlResult(ok=True, rows=[JOB_ID])
            return SqlResult(ok=True, rows=[])

        if "UPDATE public.event_refund_jobs" in normalized and "status = 'completed'" in normalized:
            job_id = JOB_ID
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "completed"
            return SqlResult(ok=True, rows=[])

        if (
            "UPDATE public.event_refund_jobs" in normalized
            and "status = 'manual_review'" in normalized
        ):
            job_id = JOB_ID
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "manual_review"
            return SqlResult(ok=True, rows=[])

        if (
            "UPDATE public.event_refund_jobs" in normalized
            and "status = 'awaiting_payout'" in normalized
        ):
            job_id = JOB_ID
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "awaiting_payout"
                self.jobs[job_id]["refund_id"] = REFUND_ID
                self.jobs[job_id]["payout_id"] = PAYOUT_ID
            return SqlResult(ok=True, rows=[])

        if (
            "UPDATE public.event_refund_jobs" in normalized
            and "status = 'needs_destination'" in normalized
        ):
            job_id = JOB_ID
            if job_id in self.jobs:
                self.jobs[job_id]["status"] = "needs_destination"
            return SqlResult(ok=True, rows=[])

        requeue = re.search(r"SET status = '(queued|dead)'", normalized)
        if "UPDATE public.event_refund_jobs" in normalized and requeue:
            job = self.jobs.get(JOB_ID)
            if job is not None:
                job["status"] = requeue.group(1)
                error = re.search(r"last_error = '([^']*)'", normalized)
                job["last_error"] = error.group(1) if error else ""
                retry = re.search(r"next_retry_at = '([^']*)'", normalized)
                job["next_retry_at"] = retry.group(1) if retry else ""
            return SqlResult(ok=True, rows=[])

        if normalized.startswith(
            "SELECT id::text, event_id::text, order_id::text, customer_id::text"
        ):
            job = self.jobs.get(JOB_ID)
            if job is None:
                return SqlResult(ok=True, rows=[])
            row = "|".join(
                [
                    job["id"],
                    job["event_id"],
                    job["order_id"],
                    job["customer_id"],
                    job["source"],
                    job["source_key"],
                    job["amount_ngwee"],
                    job["status"],
                    job["refund_id"],
                    job["payout_id"],
                    job["attempts"],
                    job["next_retry_at"],
                    job["last_error"],
                ]
            )
            return SqlResult(ok=True, rows=[row])

        if normalized.startswith("SELECT id::text FROM public.event_refund_jobs WHERE status IN"):
            rows = [
                job["id"]
                for job in self.jobs.values()
                if job["status"] in {"queued", "awaiting_payout"}
            ]
            return SqlResult(ok=True, rows=rows)

        return SqlResult(ok=True, rows=[])


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._maybe_single = False

    def select(self, _columns: str) -> FakeQuery:
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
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

    def execute(self) -> MagicMock:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeTable:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, columns: str) -> FakeQuery:
        return FakeQuery(self, []).select(columns)


class FakeAuthAdmin:
    """auth.admin.get_user_by_id stand-in: confirmed phone by default."""

    def __init__(self, phone: str | None, confirmed: bool, error: Exception | None) -> None:
        self._phone = phone
        self._confirmed = confirmed
        self._error = error

    def get_user_by_id(self, _user_id: str) -> Any:
        if self._error is not None:
            raise self._error
        user = SimpleNamespace(
            phone=self._phone,
            phone_confirmed_at="2026-12-01T00:00:00Z" if self._confirmed else None,
        )
        return SimpleNamespace(user=user)


class FakeClient:
    def __init__(
        self,
        tables: dict[str, list[dict[str, Any]]],
        *,
        auth_phone: str | None = "260971234567",
        auth_confirmed: bool = True,
        auth_error: Exception | None = None,
    ) -> None:
        self.tables = {name: FakeTable(rows) for name, rows in tables.items()}
        self.auth = SimpleNamespace(admin=FakeAuthAdmin(auth_phone, auth_confirmed, auth_error))

    def table(self, name: str) -> FakeTable:
        return self.tables.setdefault(name, FakeTable([]))


class FakeService:
    def __init__(self, client: FakeClient) -> None:
        self.client = client


def test_compute_job_retry_backoff_seconds_doubles() -> None:
    assert compute_job_retry_backoff_seconds(1) == 120
    assert compute_job_retry_backoff_seconds(2) == 240
    assert compute_job_retry_backoff_seconds(3) == 480


def test_enqueue_and_amount_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    state = FakeSqlState()
    monkeypatch.setattr(
        "app.services.events.refund_jobs.run_sql_script",
        state.run,
    )
    amount = order_ticket_refund_amount_ngwee(ORDER_ID)
    assert amount == 25_000
    assert enqueue_organiser_cancel_refund_job(
        event_id=EVENT_ID,
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        amount_ngwee=amount,
    )
    assert not enqueue_organiser_cancel_refund_job(
        event_id=EVENT_ID,
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
        amount_ngwee=amount,
    )


def test_load_customer_refund_destination_resolves_phone_and_rail() -> None:
    service = FakeService(
        FakeClient(
            {
                "profiles": [{"id": CUSTOMER_ID, "phone": "+260971234567"}],
                "orders": [{"id": ORDER_ID, "checkout_group_id": GROUP_ID}],
                "payments": [
                    {
                        "checkout_group_id": GROUP_ID,
                        "status": "success",
                        "rail": "airtel",
                    }
                ],
            }
        )
    )
    destination = load_customer_refund_destination(
        service,
        order_id=ORDER_ID,
        customer_id=CUSTOMER_ID,
    )
    assert destination == ("+260971234567", "airtel")


def _destination_tables() -> dict[str, list[dict[str, Any]]]:
    return {
        "profiles": [{"id": CUSTOMER_ID, "phone": "+260971234567"}],
        "orders": [{"id": ORDER_ID, "checkout_group_id": GROUP_ID}],
        "payments": [{"checkout_group_id": GROUP_ID, "status": "success", "rail": "mtn"}],
    }


@pytest.mark.parametrize(
    "client_kwargs",
    [
        {"auth_phone": None, "auth_confirmed": False},  # email-only account
        {"auth_phone": "260971234567", "auth_confirmed": False},  # pending, never verified
        {"auth_phone": "260972000000", "auth_confirmed": True},  # profile differs from verified
    ],
)
def test_refund_destination_requires_auth_confirmed_matching_phone(
    client_kwargs: dict[str, Any],
) -> None:
    service = FakeService(FakeClient(_destination_tables(), **client_kwargs))
    assert (
        load_customer_refund_destination(service, order_id=ORDER_ID, customer_id=CUSTOMER_ID)
        is None
    )


def _paid_by_momo_tables(
    *, rail: str = "airtel", payer: str | None = "0961234567"
) -> dict[str, list[dict[str, Any]]]:
    tables = _destination_tables()
    payment: dict[str, Any] = {"checkout_group_id": GROUP_ID, "status": "success", "rail": rail}
    if payer is not None:
        payment["raw"] = {"payer_phone": payer}
    tables["payments"] = [payment]
    return tables


def test_refund_destination_is_the_paying_momo_number_even_for_email_only_account() -> None:
    # No confirmed phone and a profile number that differs: the payment proves the payer.
    client = FakeClient(_paid_by_momo_tables(), auth_phone=None, auth_confirmed=False)
    destination = load_customer_refund_destination(
        FakeService(client), order_id=ORDER_ID, customer_id=CUSTOMER_ID
    )
    assert destination == ("+260961234567", "airtel")


def test_refund_destination_paying_number_needs_no_auth_lookup() -> None:
    client = FakeClient(_paid_by_momo_tables(), auth_error=RuntimeError("gotrue down"))
    destination = load_customer_refund_destination(
        FakeService(client), order_id=ORDER_ID, customer_id=CUSTOMER_ID
    )
    assert destination == ("+260961234567", "airtel")


@pytest.mark.parametrize(
    "tables",
    [
        _paid_by_momo_tables(rail="card", payer=None),  # card: no number to trust
        _paid_by_momo_tables(rail="card", payer="0961234567"),  # card rail never counts
        _paid_by_momo_tables(payer="12345"),  # malformed payer number
        _paid_by_momo_tables(payer="+447911123456"),  # not a Zambian mobile
    ],
)
def test_refund_destination_parks_when_no_momo_payer_and_phone_unverified(
    tables: dict[str, list[dict[str, Any]]],
) -> None:
    client = FakeClient(tables, auth_phone=None, auth_confirmed=False)
    assert (
        load_customer_refund_destination(
            FakeService(client), order_id=ORDER_ID, customer_id=CUSTOMER_ID
        )
        is None
    )


def test_refund_destination_ignores_unpaid_attempts() -> None:
    tables = _paid_by_momo_tables()
    tables["payments"][0]["status"] = "pending"
    client = FakeClient(tables, auth_phone=None, auth_confirmed=False)
    assert (
        load_customer_refund_destination(
            FakeService(client), order_id=ORDER_ID, customer_id=CUSTOMER_ID
        )
        is None
    )


def test_process_job_refunds_the_paying_number_for_email_only_customer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = _queued_job()
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    client = FakeClient(_paid_by_momo_tables(), auth_phone=None, auth_confirmed=False)
    exec_result = RefundExecutionResult(
        refund_id=REFUND_ID,
        order_id=ORDER_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=25_000,
        payout_id=PAYOUT_ID,
        lenco_reference="rfd-test",
        ledger_transaction_ids=("ledger-1",),
        breakdown={},
        created=True,
    )
    state.refunds[REFUND_ID] = "awaiting_payout"
    with patch(
        "app.services.events.refund_jobs.execute_refund", return_value=exec_result
    ) as execute:
        process_event_refund_job(FakeService(client), JOB_ID)

    kwargs = execute.call_args.kwargs
    assert kwargs["customer_momo"] == "+260961234567"
    assert kwargs["customer_rail"] == "airtel"


def test_refund_destination_auth_outage_raises_instead_of_reporting_unverified() -> None:
    service = FakeService(FakeClient(_destination_tables(), auth_error=RuntimeError("gotrue down")))
    with pytest.raises(AuthLookupError):
        load_customer_refund_destination(service, order_id=ORDER_ID, customer_id=CUSTOMER_ID)


def _queued_job(attempts: str = "0") -> dict[str, str]:
    return {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": SOURCE_ORGANISER_CANCEL,
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": "25000",
        "status": "queued",
        "refund_id": "",
        "payout_id": "",
        "attempts": attempts,
        "next_retry_at": "",
        "last_error": "",
    }


@pytest.mark.parametrize(
    "client_kwargs",
    [
        {"auth_phone": None, "auth_confirmed": False},
        {"auth_phone": "260971234567", "auth_confirmed": False},
        {"auth_phone": "260972000000", "auth_confirmed": True},
    ],
)
def test_process_job_parks_unverified_phone_and_never_executes_refund(
    monkeypatch: pytest.MonkeyPatch, client_kwargs: dict[str, Any]
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = _queued_job()
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    service = FakeService(FakeClient(_destination_tables(), **client_kwargs))

    with patch("app.services.events.refund_jobs.execute_refund") as execute:
        outcome = process_event_refund_job(service, JOB_ID)

    execute.assert_not_called()
    assert outcome == EventRefundJobProcessResult(
        JOB_ID, "needs_destination", "missing_customer_momo"
    )
    assert state.jobs[JOB_ID]["status"] == "needs_destination"
    assert state.jobs[JOB_ID]["refund_id"] == ""


def test_process_job_retries_with_backoff_on_auth_outage_and_never_executes_refund(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = _queued_job()
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    service = FakeService(FakeClient(_destination_tables(), auth_error=RuntimeError("gotrue down")))

    with patch("app.services.events.refund_jobs.execute_refund") as execute:
        outcome = process_event_refund_job(service, JOB_ID)

    execute.assert_not_called()
    assert outcome.outcome == "retried"
    assert outcome.reason == "auth_lookup_unavailable"
    assert state.jobs[JOB_ID]["status"] == "queued"
    assert state.jobs[JOB_ID]["last_error"] == "auth_lookup_unavailable"
    assert state.jobs[JOB_ID]["next_retry_at"]


def test_process_job_goes_dead_after_max_attempts_of_auth_outage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = _queued_job(attempts=str(MAX_JOB_ATTEMPTS))
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    service = FakeService(FakeClient(_destination_tables(), auth_error=RuntimeError("gotrue down")))

    with patch("app.services.events.refund_jobs.execute_refund") as execute:
        outcome = process_event_refund_job(service, JOB_ID)

    execute.assert_not_called()
    assert outcome.outcome == "dead"
    assert state.jobs[JOB_ID]["status"] == "dead"


def test_refund_destination_accepts_equivalent_phone_formats() -> None:
    tables = _destination_tables()
    tables["profiles"] = [{"id": CUSTOMER_ID, "phone": "0971234567"}]
    service = FakeService(FakeClient(tables, auth_phone="260971234567"))
    destination = load_customer_refund_destination(
        service, order_id=ORDER_ID, customer_id=CUSTOMER_ID
    )
    assert destination == ("+260971234567", "mtn")


def test_process_job_needs_destination_when_profile_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": SOURCE_ORGANISER_CANCEL,
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": "25000",
        "status": "queued",
        "refund_id": "",
        "payout_id": "",
        "attempts": "0",
        "next_retry_at": "",
        "last_error": "",
    }
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    service = FakeService(FakeClient({"profiles": [], "orders": [], "payments": []}))

    outcome = process_event_refund_job(service, JOB_ID)
    assert outcome == EventRefundJobProcessResult(
        JOB_ID,
        "needs_destination",
        "missing_customer_momo",
    )
    assert state.jobs[JOB_ID]["status"] == "needs_destination"


def test_process_job_executes_refund_and_waits_for_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": SOURCE_ORGANISER_CANCEL,
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": "25000",
        "status": "queued",
        "refund_id": "",
        "payout_id": "",
        "attempts": "0",
        "next_retry_at": "",
        "last_error": "",
    }
    state.refunds[REFUND_ID] = "awaiting_payout"
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)

    service = FakeService(
        FakeClient(
            {
                "profiles": [{"id": CUSTOMER_ID, "phone": "+260971234567"}],
                "orders": [{"id": ORDER_ID, "checkout_group_id": GROUP_ID}],
                "payments": [{"checkout_group_id": GROUP_ID, "status": "success", "rail": "mtn"}],
            }
        )
    )

    exec_result = RefundExecutionResult(
        refund_id=REFUND_ID,
        order_id=ORDER_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=25_000,
        payout_id=PAYOUT_ID,
        lenco_reference="rfd-test",
        ledger_transaction_ids=("ledger-1",),
        breakdown={},
        created=True,
    )

    with patch("app.services.events.refund_jobs.execute_refund", return_value=exec_result):
        outcome = process_event_refund_job(service, JOB_ID)

    assert outcome.outcome == "awaiting_payout"
    assert state.jobs[JOB_ID]["status"] == "awaiting_payout"
    assert state.jobs[JOB_ID]["refund_id"] == REFUND_ID


def _banded_job(amount: str) -> dict[str, str]:
    return {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": "buyer_cancel",
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": amount,
        "status": "queued",
        "refund_id": "",
        "payout_id": "",
        "attempts": "0",
        "next_retry_at": "",
        "last_error": "",
    }


def _destination_service() -> Any:
    return FakeService(
        FakeClient(
            {
                "profiles": [{"id": CUSTOMER_ID, "phone": "+260971234567"}],
                "orders": [{"id": ORDER_ID, "checkout_group_id": GROUP_ID}],
                "payments": [{"checkout_group_id": GROUP_ID, "status": "success", "rail": "mtn"}],
            }
        )
    )


@pytest.mark.parametrize("banded_amount", [4_750, 2_500])
def test_process_job_refunds_only_the_banded_job_amount(
    monkeypatch: pytest.MonkeyPatch, banded_amount: int
) -> None:
    """C4: a K50 ticket cancelled in the minus-5% / 50% band refunds the band, not K50."""
    state = FakeSqlState()
    state.jobs[JOB_ID] = _banded_job(str(banded_amount))
    state.refunds[REFUND_ID] = "awaiting_payout"
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)

    exec_result = RefundExecutionResult(
        refund_id=REFUND_ID,
        order_id=ORDER_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=banded_amount,
        payout_id=PAYOUT_ID,
        lenco_reference="rfd-test",
        ledger_transaction_ids=("ledger-1",),
        breakdown={},
        created=True,
    )
    with patch(
        "app.services.events.refund_jobs.execute_refund", return_value=exec_result
    ) as mocked:
        outcome = process_event_refund_job(_destination_service(), JOB_ID)

    assert outcome.outcome == "awaiting_payout"
    kwargs = mocked.call_args.kwargs
    assert kwargs["item_ngwee_override"] == banded_amount
    assert isinstance(kwargs["item_ngwee_override"], int)
    assert kwargs["delivery_fee_ngwee_override"] == 0
    assert kwargs["lane"] == 1


@pytest.mark.parametrize("bad_amount", ["0", "-100", "abc", ""])
def test_process_job_with_invalid_amount_goes_to_manual_review_without_refund(
    monkeypatch: pytest.MonkeyPatch, bad_amount: str
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = _banded_job(bad_amount)
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)

    with patch("app.services.events.refund_jobs.execute_refund") as mocked:
        outcome = process_event_refund_job(_destination_service(), JOB_ID)

    mocked.assert_not_called()
    assert outcome.outcome == "manual_review"
    assert outcome.reason == "invalid_job_amount"
    assert state.jobs[JOB_ID]["status"] == "manual_review"


def test_sync_job_marks_completed_when_refund_provider_paid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": SOURCE_ORGANISER_CANCEL,
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": "25000",
        "status": "awaiting_payout",
        "refund_id": REFUND_ID,
        "payout_id": PAYOUT_ID,
        "attempts": "1",
        "next_retry_at": "",
        "last_error": "",
    }
    state.refunds[REFUND_ID] = "completed"
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)

    assert sync_event_refund_job_for_refund(FakeService(FakeClient({})), refund_id=REFUND_ID)
    assert state.jobs[JOB_ID]["status"] == "completed"


def test_sweep_processes_candidate_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    state = FakeSqlState()
    state.jobs[JOB_ID] = {
        "id": JOB_ID,
        "event_id": EVENT_ID,
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "source": SOURCE_ORGANISER_CANCEL,
        "source_key": SOURCE_KEY_V1,
        "amount_ngwee": "25000",
        "status": "queued",
        "refund_id": "",
        "payout_id": "",
        "attempts": "0",
        "next_retry_at": "",
        "last_error": "",
    }
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)

    with patch(
        "app.services.events.refund_jobs.process_event_refund_job",
        return_value=EventRefundJobProcessResult(JOB_ID, "needs_destination"),
    ):
        result = sweep_event_refund_jobs(FakeService(FakeClient({})), limit=10)

    assert result.scanned == 1
    assert result.needs_destination == 1


def test_tick_requires_internal_token() -> None:
    from app.main import create_app
    from app.services.events.refund_jobs import EventRefundJobSweepResult
    from fastapi.testclient import TestClient

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        denied = client.post("/internal/event-refund-jobs/tick")
        assert denied.status_code == 401

        with patch(
            "app.routers.internal_event_refund_jobs.sweep_event_refund_jobs",
            return_value=EventRefundJobSweepResult(
                scanned=1,
                executed=0,
                awaiting_payout=1,
                needs_destination=0,
                manual_review=0,
                completed=0,
                retried=0,
                dead=0,
                skipped=0,
            ),
        ):
            ok = client.post(
                "/internal/event-refund-jobs/tick",
                headers={"X-Internal-Token": "dev-internal-event-refund-jobs"},
            )
        assert ok.status_code == 200
        assert ok.json()["awaiting_payout"] == 1


# --- fix/event-ticket-integrity: partial refunds must not collapse or over-refund ---


def test_refund_idempotency_key_is_per_job_for_partial_sources() -> None:
    from app.services.events.refund_jobs import refund_idempotency_key

    organiser = refund_idempotency_key(
        {
            "event_id": EVENT_ID,
            "order_id": ORDER_ID,
            "source": SOURCE_ORGANISER_CANCEL,
            "source_key": SOURCE_KEY_V1,
        }
    )
    # Whole-order organiser key is unchanged (in-flight jobs keep their dedup key).
    assert organiser == f"evt-refund-{EVENT_ID}-{ORDER_ID}"
    ticket_1 = refund_idempotency_key(
        {"event_id": EVENT_ID, "order_id": ORDER_ID, "source": "buyer_cancel", "source_key": "t1"}
    )
    ticket_2 = refund_idempotency_key(
        {"event_id": EVENT_ID, "order_id": ORDER_ID, "source": "buyer_cancel", "source_key": "t2"}
    )
    opt_out = refund_idempotency_key(
        {
            "event_id": EVENT_ID,
            "order_id": ORDER_ID,
            "source": "reschedule_opt_out",
            "source_key": "t1",
        }
    )
    assert len({organiser, ticket_1, ticket_2, opt_out}) == 4


def test_second_ticket_buyer_cancel_executes_its_own_refund(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Before: every job of an order shared one execute_refund key, so ticket 2's
    refund returned ticket 1's refund row and the buyer was never paid for it."""
    state = FakeSqlState()
    job = _banded_job("4750")
    job["source_key"] = "ticket-2"
    state.jobs[JOB_ID] = job
    state.refunds[REFUND_ID] = "awaiting_payout"
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    exec_result = RefundExecutionResult(
        refund_id=REFUND_ID,
        order_id=ORDER_ID,
        lane=1,
        phase=RefundPhase.PRE_RELEASE,
        amount_ngwee=4_750,
        payout_id=PAYOUT_ID,
        lenco_reference="rfd-test",
        ledger_transaction_ids=("ledger-1",),
        breakdown={},
        created=True,
    )
    with patch(
        "app.services.events.refund_jobs.execute_refund", return_value=exec_result
    ) as mocked:
        process_event_refund_job(_destination_service(), JOB_ID)
    key = mocked.call_args.kwargs["idempotency_key"]
    assert key != f"evt-refund-{EVENT_ID}-{ORDER_ID}"
    assert key.endswith("-buyer_cancel-ticket-2")


def test_organiser_cancel_amount_nets_out_queued_partial_refunds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.events.refund_jobs import organiser_cancel_refund_amount_ngwee

    def fake_sql(script: str) -> SqlResult:
        normalized = " ".join(script.split())
        if "FROM public.event_refund_jobs" in normalized and "source <>" in normalized:
            assert "status <> 'dead'" in normalized
            return SqlResult(ok=True, rows=["9500"])  # one K100 ticket refunded at 95%
        if "order_items oi" in normalized:
            return SqlResult(ok=True, rows=["30000"])  # 3 tickets x K100
        raise AssertionError(normalized)

    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", fake_sql)
    # Remaining 2 tickets + the 5% admin fee withheld from the first → escrow drains to 0.
    assert organiser_cancel_refund_amount_ngwee(ORDER_ID) == 20_500


def test_organiser_cancel_amount_never_negative(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.events.refund_jobs import organiser_cancel_refund_amount_ngwee

    def fake_sql(script: str) -> SqlResult:
        if "source <>" in script:
            return SqlResult(ok=True, rows=["30000"])
        return SqlResult(ok=True, rows=["30000"])

    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", fake_sql)
    assert organiser_cancel_refund_amount_ngwee(ORDER_ID) == 0


def test_organiser_cancel_job_stays_queued_while_payouts_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#780 interplay: cancellation queues the job; the kill switch leaves it queued."""
    monkeypatch.setenv("PAYOUTS_ENABLED", "false")
    state = FakeSqlState()
    monkeypatch.setattr("app.services.events.refund_jobs.run_sql_script", state.run)
    assert enqueue_organiser_cancel_refund_job(
        event_id=EVENT_ID, order_id=ORDER_ID, customer_id=CUSTOMER_ID, amount_ngwee=25_000
    )
    with patch("app.services.events.refund_jobs.execute_refund") as mocked:
        outcome = process_event_refund_job(_destination_service(), JOB_ID)
    mocked.assert_not_called()
    assert outcome.reason == "payouts_disabled"
    assert state.jobs[JOB_ID]["status"] == "queued"
    assert state.jobs[JOB_ID]["attempts"] == "0"
