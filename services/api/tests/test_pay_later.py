"""Pay-later for unpaid orders: window config, sweeper notices, reminder, customer flags."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from app.errors import AppError
from app.routers import customer_orders as co
from app.routers import internal_order_jobs as jobs
from app.services.notifications import unpaid
from app.services.orders.unpaid_window import (
    DEFAULT_WINDOW_MINUTES,
    MAX_WINDOW_MINUTES,
    MIN_WINDOW_MINUTES,
    load_window_minutes,
    parse_window_minutes,
    pay_by,
)

CUSTOMER = "7ca8e9f4-4fc7-487d-bb43-069f3b0dcddf"


class TestWindow:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, DEFAULT_WINDOW_MINUTES),
            (120, 120),
            (45, 45),
            ("90", 90),
            ('"90"', 90),
            (True, DEFAULT_WINDOW_MINUTES),
            (MIN_WINDOW_MINUTES - 1, DEFAULT_WINDOW_MINUTES),
            (MAX_WINDOW_MINUTES + 1, DEFAULT_WINDOW_MINUTES),
            (-5, DEFAULT_WINDOW_MINUTES),
            ("soon", DEFAULT_WINDOW_MINUTES),
            ({"x": 1}, DEFAULT_WINDOW_MINUTES),
        ],
    )
    def test_parse(self, raw: Any, expected: int) -> None:
        assert parse_window_minutes(raw) == expected

    def test_default_is_two_hours(self) -> None:
        assert DEFAULT_WINDOW_MINUTES == 120

    def test_load_reads_the_config_row(self) -> None:
        client = _ConfigClient([{"value": 60}])
        assert load_window_minutes(client) == 60

    def test_load_defaults_on_missing_row_or_error(self) -> None:
        assert load_window_minutes(_ConfigClient([])) == 120
        assert load_window_minutes(_ConfigClient(None, boom=True)) == 120

    def test_pay_by_is_creation_plus_window(self) -> None:
        deadline = pay_by("2026-12-07T10:00:00+00:00", 120)
        assert deadline == datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


class _ConfigClient:
    def __init__(self, rows: list[dict[str, Any]] | None, *, boom: bool = False) -> None:
        self._rows = rows
        self._boom = boom

    def table(self, _name: str) -> _ConfigClient:
        return self

    def select(self, *_a: Any) -> _ConfigClient:
        return self

    def eq(self, *_a: Any) -> _ConfigClient:
        return self

    def limit(self, *_a: Any) -> _ConfigClient:
        return self

    def execute(self) -> Any:
        if self._boom:
            raise RuntimeError("db down")
        return SimpleNamespace(data=self._rows)


class TestSweeperNotices:
    def _patch(self, monkeypatch: pytest.MonkeyPatch, refuse: set[str]) -> dict[str, list[Any]]:
        seen: dict[str, list[Any]] = {"cancel": [], "notice": []}

        def fake_transition(**kwargs: Any) -> None:
            if kwargs["order_id"] in refuse:
                raise AppError(code="order_payment_in_flight", message="x", http_status=409)
            seen["cancel"].append(kwargs)

        monkeypatch.setattr(jobs, "transition_order", fake_transition)
        monkeypatch.setattr(jobs, "notify_unpaid_expired", lambda oid: seen["notice"].append(oid))
        return seen

    def test_expiry_cancels_through_the_guard_silently_and_tells_the_customer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self._patch(monkeypatch, refuse=set())
        assert jobs._process_unpaid_cancel(["o1", "o2"], 120) == (2, 0)
        assert [c["order_id"] for c in seen["cancel"]] == ["o1", "o2"]
        assert all(c["event"].value == "cancel" for c in seen["cancel"])
        assert all(c["notify"] is False for c in seen["cancel"])  # no generic "refunded" notice
        assert all("unpaid after 120 min" in c["note"] for c in seen["cancel"])
        assert seen["notice"] == ["o1", "o2"]

    def test_refused_cancel_sends_no_notice_and_is_rechecked_next_run(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Money landed or an attempt went live: the guard refuses, nobody is told."""
        seen = self._patch(monkeypatch, refuse={"paid"})
        assert jobs._process_unpaid_cancel(["paid", "o2"], 120) == (1, 1)
        assert seen["notice"] == ["o2"]

    def test_window_minutes_uses_the_new_key_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        asked: list[str] = []

        def fake_read(key: str, default: int) -> int:
            asked.append(key)
            return default

        monkeypatch.setattr(jobs, "_read_config_int", fake_read)
        assert jobs._unpaid_window_minutes() == 120
        assert asked == ["unpaid_order_window_minutes"]
        monkeypatch.setattr(jobs, "_read_config_int", lambda *_a: 3)  # below the minimum
        assert jobs._unpaid_window_minutes() == 120


class TestReminderJob:
    def test_candidate_sql_is_the_last_thirty_minute_band_without_live_attempts(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        scripts: list[str] = []

        def fake_sql(script: str) -> Any:
            scripts.append(script)
            return SimpleNamespace(ok=True, rows=["o1"], error=None)

        monkeypatch.setattr(jobs, "run_sql_script", fake_sql)
        now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
        assert jobs._list_unpaid_reminder_candidates(
            limit=10, cursor=None, now=now, minutes=120
        ) == ["o1"]
        sql = scripts[0]
        assert "o.status = 'placed'" in sql and "o.cod = false" in sql
        assert (now - timedelta(minutes=90)).isoformat() in sql  # 30 min before expiry
        assert (now - timedelta(minutes=120)).isoformat() in sql  # not already expired
        assert "'initiated', 'ussd_pushed', 'pay_offline', 'success'" in sql

    def test_job_notifies_each_order_once_per_tick(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(jobs, "_unpaid_window_minutes", lambda: 120)
        monkeypatch.setattr(jobs, "_list_unpaid_reminder_candidates", lambda **_k: ["o1", "o2"])
        written = {"o1"}  # o1 already has its bell row (dedupe)

        def fake_notice(order_id: str) -> bool:
            if order_id in written:
                return False
            written.add(order_id)
            return True

        monkeypatch.setattr(jobs, "notify_unpaid_reminder", fake_notice)
        first = asyncio.run(jobs.remind_unpaid_batch())
        assert (first.scanned, first.processed, first.skipped) == (2, 1, 1)
        second = asyncio.run(jobs.remind_unpaid_batch())
        assert second.processed == 0


class _NoticeClient:
    """Records in_app_notifications inserts; a repeated dedupe_key raises a unique violation."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self._table = ""
        self._pending: dict[str, Any] | None = None

    def table(self, name: str) -> _NoticeClient:
        self._table, self._pending = name, None
        return self

    def select(self, *_a: Any) -> _NoticeClient:
        return self

    def eq(self, *_a: Any) -> _NoticeClient:
        return self

    def maybe_single(self) -> _NoticeClient:
        return self

    def insert(self, row: dict[str, Any]) -> _NoticeClient:
        self._pending = row
        return self

    def execute(self) -> Any:
        if self._table == "orders":
            return SimpleNamespace(data={"customer_id": CUSTOMER})
        row = self._pending or {}
        if any(r["dedupe_key"] == row["dedupe_key"] for r in self.rows):
            err = RuntimeError("duplicate")
            err.code = "23505"  # type: ignore[attr-defined]
            raise err
        self.rows.append(row)
        return SimpleNamespace(data=[row])


class TestNotices:
    def test_expired_notice_is_in_app_to_the_customer_and_idempotent(self) -> None:
        client = _NoticeClient()
        assert unpaid.notify_unpaid_expired("11111111-aaaa", client=client) is True
        assert unpaid.notify_unpaid_expired("11111111-aaaa", client=client) is False
        assert len(client.rows) == 1
        row = client.rows[0]
        assert row["recipient_user_id"] == CUSTOMER and row["audience"] == "customer"
        assert row["i18n_key"] == "notifications.inApp.customer.unpaid_order_expired"
        assert row["link_path"] == "/account/orders"
        assert row["dedupe_key"] == "unpaid_order_expired:11111111-aaaa"

    def test_reminder_and_expiry_do_not_share_a_dedupe_key(self) -> None:
        client = _NoticeClient()
        assert unpaid.notify_unpaid_reminder("o1", client=client) is True
        assert unpaid.notify_unpaid_expired("o1", client=client) is True
        assert len(client.rows) == 2

    def test_notice_failure_never_raises(self) -> None:
        class Boom:
            def table(self, _n: str) -> Boom:
                raise RuntimeError("db down")

        assert unpaid.notify_unpaid_expired("o1", client=Boom()) is False


class TestCustomerFlags:
    def _row(self, **kw: Any) -> dict[str, Any]:
        return {
            "id": "o1",
            "vendor_id": "v1",
            "status": "placed",
            "fulfilment": "pickup",
            "cod": False,
            "created_at": "2026-12-07T10:00:00+00:00",
            "delivery_fee_ngwee": 0,
            "coupon_discount_ngwee": 0,
            **kw,
        }

    def test_placed_unpaid_prepaid_is_awaiting_with_deadline(self) -> None:
        summary = co._build_order_summary(
            order_row=self._row(), vendor_name="V", items=[], paid=False, window_minutes=120
        )
        assert summary.awaiting_payment is True
        assert summary.pay_by == "2026-12-07T12:00:00+00:00"

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"paid": True},
            {"row": {"cod": True}},
            {"row": {"status": "cancelled"}},
            {"row": {"status": "confirmed"}},
        ],
    )
    def test_paid_cod_and_non_placed_orders_are_never_awaiting(
        self, kwargs: dict[str, Any]
    ) -> None:
        summary = co._build_order_summary(
            order_row=self._row(**kwargs.get("row", {})),
            vendor_name="V",
            items=[],
            paid=kwargs.get("paid", False),
        )
        assert summary.awaiting_payment is False and summary.pay_by is None


class TestClaimMigration:
    """Pay now after a closed attempt: claim_payable_payment must not be blocked by `cancelled`."""

    SQL = (
        __import__("pathlib").Path(__file__).resolve().parents[3]
        / "supabase/migrations/20261212020000_claim_payment_after_cancelled_attempt.sql"
    ).read_text()

    def test_cancelled_attempt_no_longer_blocks_a_new_claim(self) -> None:
        assert "p.status not in ('failed','cancelled')" in self.SQL
        assert "p.status<>'cancelled'" in self.SQL

    def test_success_live_expired_and_exception_guards_are_kept(self) -> None:
        assert "p.status='success' or" in self.SQL  # a paid checkout is never claimable again
        assert "'unresolved_attempt'" in self.SQL  # live/expired/unterminated failed still block
        assert "'collection_exception'" in self.SQL  # a late-collected closed prompt blocks
        assert "c.status <> 'pending'" in self.SQL and "o.cod or o.status <> 'placed'" in self.SQL
        assert "grant execute" in self.SQL and "to service_role" in self.SQL
        assert "from public,anon,authenticated" in self.SQL
