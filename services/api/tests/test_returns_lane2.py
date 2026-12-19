"""M09-P08 — lane-2 (change-of-mind) returns tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from app.errors import AppError
from app.services.refunds.config import load_restocking_fee_bps
from app.services.refunds.execute import RefundExecutionResult, RefundPhase
from app.services.refunds.math import (
    compute_lane2_refund,
    normalize_restocking_fee_bps,
    restocking_fee_ngwee,
)
from app.services.returns.lane2 import (
    check_eligibility,
    compute_lane2_breakdown,
    create_lane2_return,
    normalize_return_window_hours,
    preview_breakdown,
)

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_CUSTOMER_ID = "22222222-2222-2222-2222-222222222222"
ORDER_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_ITEM_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
LISTING_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
CUSTOMER_MOMO = "+260971234567"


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
        self._selected = "*"

    def select(self, columns: str) -> FakeQuery:
        self._selected = columns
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

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        self._pending_op = "update"
        self._payload = payload
        return self

    def execute(self) -> MagicMock:
        if self._pending_op == "update":
            assert self._payload is not None
            changed = self._parent._filter_rows(self._filters)
            for row in changed:
                row.update(self._payload)
            return MagicMock(data=changed)
        if self._pending_op == "insert":
            assert self._payload is not None
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = str(uuid4())
            self._parent.rows.append(row)
            return MagicMock(data=[row])
        rows = self._parent._filter_rows(self._filters)
        if self._order is not None:
            col, desc = self._order
            rows = sorted(rows, key=lambda r: r.get(col, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return MagicMock(data=rows[0] if rows else None)
        return MagicMock(data=rows)


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def select(self, columns: str) -> FakeQuery:
        return FakeQuery(self, []).select(columns)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)

    def update(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).update(payload)

    def _filter_rows(self, filters: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        result = list(self.rows)
        for op, column, value in filters:
            if op == "eq":
                result = [row for row in result if row.get(column) == value]
        return result


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "order_items": FakeTable(),
            "orders": FakeTable(),
            "order_item_products": FakeTable(),
            "vendor_listings": FakeTable(),
            "order_events": FakeTable(),
            "returns": FakeTable(),
            "platform_config": FakeTable(),
            "refunds": FakeTable(),
            "payouts": FakeTable(),
            "ledger_transactions": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


class FakeServiceClient:
    def __init__(self, client: FakeSupabaseClient) -> None:
        self.client = client


def _seed_eligible_order(
    fake: FakeSupabaseClient,
    *,
    customer_id: str = CUSTOMER_ID,
    returnable: bool = True,
    return_window_hours: int = 72,
    delivered_at: datetime | None = None,
    item_ngwee: int = 200_000,
    delivery_fee: int = 10_000,
) -> None:
    fake.tables["order_items"].rows.append(
        {
            "id": ORDER_ITEM_ID,
            "order_id": ORDER_ID,
            "qty": 1,
            "unit_price_ngwee": item_ngwee,
        }
    )
    fake.tables["orders"].rows.append(
        {
            "id": ORDER_ID,
            "customer_id": customer_id,
            "delivery_fee_ngwee": delivery_fee,
            "status": "delivered",
        }
    )
    fake.tables["order_item_products"].rows.append(
        {
            "order_item_id": ORDER_ITEM_ID,
            "listing_id": LISTING_ID,
        }
    )
    fake.tables["vendor_listings"].rows.append(
        {
            "id": LISTING_ID,
            "returnable": returnable,
            "return_window_hours": return_window_hours,
        }
    )
    if delivered_at is not None:
        fake.tables["order_events"].rows.append(
            {
                "order_id": ORDER_ID,
                "to_status": "delivered",
                "created_at": delivered_at.isoformat(),
            }
        )


class TestNormalizeHelpers:
    def test_return_window_clamp(self) -> None:
        assert normalize_return_window_hours(None) == 48
        assert normalize_return_window_hours(24) == 48
        assert normalize_return_window_hours(72) == 72
        assert normalize_return_window_hours(999) == 168

    def test_restocking_bps_default_and_clamp(self) -> None:
        # Single bps representation (shared with lane-1 / disputes): default 1000
        # (10%), clamp 500–1500. No lossy whole-percent hop.
        assert normalize_restocking_fee_bps(None) == 1000
        assert normalize_restocking_fee_bps(300) == 500
        assert normalize_restocking_fee_bps(2000) == 1500
        assert normalize_restocking_fee_bps(1250) == 1250


class TestLane2FeeMath:
    @pytest.mark.parametrize(
        ("bps", "item", "outbound", "transport", "expected_restocking", "expected_refund"),
        [
            (500, 200_000, 10_000, 5_000, 10_000, 175_000),
            (1000, 200_000, 10_000, 5_000, 20_000, 165_000),
            (1500, 200_000, 10_000, 5_000, 30_000, 155_000),
            (1000, 123_456, 0, 0, 12_345, 111_111),
            (1500, 1_000, 500, 400, 150, 0),
            # 1250 bps (12.5%) survives intact — the old pct path truncated to 12%.
            (1250, 200_000, 10_000, 5_000, 25_000, 160_000),
        ],
    )
    def test_compute_lane2_breakdown_goldens(
        self,
        bps: int,
        item: int,
        outbound: int,
        transport: int,
        expected_restocking: int,
        expected_refund: int,
    ) -> None:
        breakdown = compute_lane2_breakdown(
            item_ngwee=item,
            outbound_delivery_ngwee=outbound,
            return_transport_ngwee=transport,
            restocking_fee_bps=bps,
        )
        assert breakdown.item == max(0, item)
        assert breakdown.outbound_delivery == max(0, outbound)
        assert breakdown.return_transport == max(0, transport)
        assert breakdown.restocking == expected_restocking
        assert breakdown.refund_ngwee == expected_refund
        assert breakdown.refund_ngwee >= 0

    def test_breakdown_matches_m08_lane2_execution(self) -> None:
        item = 250_000
        outbound = 12_500
        transport = 7_500
        bps = 1000
        preview = compute_lane2_breakdown(
            item_ngwee=item,
            outbound_delivery_ngwee=outbound,
            return_transport_ngwee=transport,
            restocking_fee_bps=bps,
        )
        executed = compute_lane2_refund(
            item_ngwee=item,
            outbound_delivery_ngwee=outbound,
            return_transport_ngwee=transport,
            restocking_fee_bps=bps,
        )
        assert preview.restocking == executed.restocking_fee_ngwee
        assert preview.refund_ngwee == executed.refund_ngwee


class TestEligibilityMatrix:
    def test_flag_off_ineligible(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(fake, returnable=False)
        result = check_eligibility(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
        )
        assert result.eligible is False
        assert result.reason == "listing_not_returnable"

    def test_window_expired_ineligible(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            return_window_hours=48,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=49),
        )
        result = check_eligibility(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
        )
        assert result.eligible is False
        assert result.reason == "return_window_expired"

    def test_owner_mismatch_ineligible(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=12),
        )
        result = check_eligibility(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=OTHER_CUSTOMER_ID,
        )
        assert result.eligible is False
        assert result.reason == "owner_mismatch"

    def test_eligible_within_window(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            return_window_hours=72,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=71, minutes=59),
        )
        result = check_eligibility(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
        )
        assert result.eligible is True
        assert result.return_window_hours == 72


class TestRestockingConfig:
    def test_load_restocking_fee_bps_from_platform_config(self) -> None:
        fake = FakeSupabaseClient()
        fake.tables["platform_config"].rows.append({"key": "restocking_fee_bps", "value": 1250})
        assert load_restocking_fee_bps(FakeServiceClient(fake)) == 1250

    def test_load_restocking_fee_bps_defaults_when_absent(self) -> None:
        fake = FakeSupabaseClient()
        assert load_restocking_fee_bps(FakeServiceClient(fake)) == 1000

    def test_sub_percent_bps_survives_across_paths(self) -> None:
        # Regression for the bps↔pct divergence: a 1250 bps (12.5%) admin config
        # must produce the SAME restocking on the returns/lane-2 preview as the
        # direct dispute/lane-1 bps math — no `bps // 100` truncation to 12%.
        item = 200_000
        breakdown = compute_lane2_breakdown(
            item_ngwee=item,
            outbound_delivery_ngwee=10_000,
            return_transport_ngwee=5_000,
            restocking_fee_bps=1250,
        )
        assert breakdown.restocking == restocking_fee_ngwee(
            item_ngwee=item, restocking_fee_bps=1250
        )
        assert breakdown.restocking == 25_000  # 12.5%, not 24_000 (12%)


VERIFIED_DESTINATION = ("260971234567", "mtn")


@pytest.fixture(autouse=True)
def _verified_destination(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.returns.lane2.load_verified_refund_destination",
        lambda *_a, **_k: VERIFIED_DESTINATION,
    )


class TestCreateLane2Return:
    @patch("app.services.returns.lane2.execute_refund")
    def test_a_refund_that_fails_before_any_row_closes_the_return(
        self, mock_execute: MagicMock
    ) -> None:
        """No refund behind it: the return must not stay 'requested' (it would freeze the
        shop's earnings and block the buyer from asking again)."""
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        mock_execute.side_effect = AppError("ledger_account_unavailable", "down", 503)

        with pytest.raises(AppError):
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=True,
                return_transport_ngwee=5_000,
                customer_momo=CUSTOMER_MOMO,
            )

        assert fake.tables["returns"].rows[0]["status"] == "rejected"

    @patch("app.services.returns.lane2.execute_refund")
    def test_create_lane2_return_executes_matching_refund(self, mock_execute: MagicMock) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        preview = compute_lane2_breakdown(
            item_ngwee=200_000,
            outbound_delivery_ngwee=10_000,
            return_transport_ngwee=5_000,
            restocking_fee_bps=1000,
            full_item_refund=True,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=preview.refund_ngwee,
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={"refund_ngwee": preview.refund_ngwee},
            created=True,
        )

        record = create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
            return_transport_ngwee=5_000,
            customer_momo=CUSTOMER_MOMO,
        )

        assert record.refund is not None
        assert record.refund.amount_ngwee == preview.refund_ngwee
        assert record.refund.amount_ngwee == preview.refund_ngwee
        assert fake.tables["returns"].rows[0]["lane"] == 2
        mock_execute.assert_called_once()
        assert mock_execute.call_args.kwargs["lane"] == 2
        # Pilot rule: the caller's return transport is ignored, nothing is deducted.
        assert mock_execute.call_args.kwargs["return_transport_ngwee"] == 0
        assert mock_execute.call_args.kwargs["full_item_refund"] is True
        assert record.fee_breakdown == {
            "item": 200_000,
            "outbound_delivery": 0,
            "return_transport": 0,
            "restocking": 0,
            "refund_ngwee": 200_000,
        }

    @patch("app.services.returns.lane2.execute_refund")
    def test_multi_item_order_refunds_only_returned_item(self, mock_execute: MagicMock) -> None:
        """Regression: a single-item return on a multi-item order must scope the
        refund to the returned item (+ prorated delivery), never the whole order."""
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        # A second, unrelated item the customer keeps — order subtotal is now 500_000.
        fake.tables["order_items"].rows.append(
            {
                "id": "cccccccc-cccc-cccc-cccc-cccccccccccc",
                "order_id": ORDER_ID,
                "qty": 1,
                "unit_price_ngwee": 300_000,
            }
        )
        # Prorated outbound for the returned item: 10_000 * 200_000 // 500_000 = 4_000.
        prorated_delivery = 4_000
        preview = compute_lane2_breakdown(
            item_ngwee=200_000,
            outbound_delivery_ngwee=prorated_delivery,
            return_transport_ngwee=5_000,
            restocking_fee_bps=1000,
            full_item_refund=True,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=preview.refund_ngwee,
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={"refund_ngwee": preview.refund_ngwee},
            created=True,
        )

        create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
            return_transport_ngwee=5_000,
            customer_momo=CUSTOMER_MOMO,
        )

        kwargs = mock_execute.call_args.kwargs
        # The returned item's value and its prorated delivery — not the 500_000
        # order subtotal or the full 10_000 delivery.
        assert kwargs["item_ngwee_override"] == 200_000
        assert kwargs["delivery_fee_ngwee_override"] == prorated_delivery

    @patch("app.services.returns.lane2.execute_refund")
    def test_request_cannot_redirect_refund_destination(
        self, mock_execute: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """qa-1 #1224: lane 2 pays only the verified number, never the caller's."""
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        preview = compute_lane2_breakdown(
            item_ngwee=200_000,
            outbound_delivery_ngwee=10_000,
            return_transport_ngwee=0,
            restocking_fee_bps=1000,
            full_item_refund=True,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=preview.refund_ngwee,
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={"refund_ngwee": preview.refund_ngwee},
            created=True,
        )
        create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
            customer_momo="260977000000",
            customer_rail="airtel",
        )
        kwargs = mock_execute.call_args.kwargs
        assert kwargs["customer_momo"] == VERIFIED_DESTINATION[0]
        assert kwargs["customer_rail"] == VERIFIED_DESTINATION[1]

    @patch("app.services.returns.lane2.execute_refund")
    def test_works_without_any_customer_momo_in_the_request(self, mock_execute: MagicMock) -> None:
        """The router passes no number; lane 2 used to 422 on that, always."""
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=0,
        )
        preview = compute_lane2_breakdown(
            item_ngwee=200_000,
            outbound_delivery_ngwee=0,
            return_transport_ngwee=0,
            restocking_fee_bps=1000,
            full_item_refund=True,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=preview.refund_ngwee,
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={"refund_ngwee": preview.refund_ngwee},
            created=True,
        )
        record = create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
        )
        assert record.refund is not None
        assert record.refund.amount_ngwee == preview.refund_ngwee

    @patch("app.services.returns.lane2.execute_refund")
    def test_destination_lookup_outage_is_503_before_any_write(
        self, mock_execute: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.services.identity import AuthLookupError
        from app.services.returns.lane1 import load_verified_refund_destination

        # Use the real lane-1 loader (the autouse fixture stubs it) with the
        # identity lookup down: lane 2 must fail closed with a retryable 503.
        monkeypatch.setattr(
            "app.services.returns.lane2.load_verified_refund_destination",
            load_verified_refund_destination,
        )

        def down(*_a: Any, **_k: Any) -> None:
            raise AuthLookupError("gotrue down")

        monkeypatch.setattr(
            "app.services.events.refund_jobs.load_customer_refund_destination", down
        )
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        with pytest.raises(AppError) as exc:
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=True,
            )
        assert exc.value.code == "refund.destination_check_unavailable"
        assert exc.value.http_status == 503
        assert fake.tables["returns"].rows == []
        mock_execute.assert_not_called()

    @patch("app.services.returns.lane2.execute_refund")
    def test_unverified_destination_refuses_before_any_write(
        self, mock_execute: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_a: Any, **_k: Any) -> None:
            raise AppError("refund.destination_unverified", "no verified number", 422)

        monkeypatch.setattr("app.services.returns.lane2.load_verified_refund_destination", refuse)
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        with pytest.raises(AppError) as exc:
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=True,
            )
        assert exc.value.code == "refund.destination_unverified"
        assert fake.tables["returns"].rows == []
        mock_execute.assert_not_called()

    def test_create_requires_unused_declaration(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=12),
        )
        with pytest.raises(AppError) as exc:
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=False,
                customer_momo=CUSTOMER_MOMO,
            )
        assert exc.value.code == "validation_error"


class TestPilotFullItemRefund:
    """Pilot rule (King, 18 Dec 2026): change-of-mind = full item price, no deductions."""

    @pytest.mark.parametrize(
        ("item", "outbound", "transport", "bps"),
        [
            (200_000, 10_000, 5_000, 1000),
            (200_000, 0, 0, 500),
            (1_000, 500, 400, 1500),
            (123_457, 99_999, 99_999, 1500),
        ],
    )
    def test_math_refunds_item_with_zero_deductions(
        self, item: int, outbound: int, transport: int, bps: int
    ) -> None:
        result = compute_lane2_refund(
            item_ngwee=item,
            outbound_delivery_ngwee=outbound,
            return_transport_ngwee=transport,
            restocking_fee_bps=bps,
            full_item_refund=True,
        )
        assert result.refund_ngwee == item
        assert result.restocking_fee_ngwee == 0
        assert result.vendor_retained_ngwee == 0
        assert result.escrow_release_ngwee == item
        # Escrow identity the ledger template enforces still holds.
        assert (
            result.escrow_release_ngwee
            == result.refund_ngwee + result.vendor_retained_ngwee + result.restocking_fee_ngwee
        )

    def test_math_default_still_deducts_fees(self) -> None:
        """Dispute / admin lane-2 callers keep the fee-based math (no flag)."""
        result = compute_lane2_refund(
            item_ngwee=200_000,
            outbound_delivery_ngwee=10_000,
            return_transport_ngwee=5_000,
            restocking_fee_bps=1000,
        )
        assert result.refund_ngwee == 165_000

    def test_math_negative_item_never_refunds_money(self) -> None:
        result = compute_lane2_refund(
            item_ngwee=-5,
            outbound_delivery_ngwee=0,
            return_transport_ngwee=0,
            restocking_fee_bps=1000,
            full_item_refund=True,
        )
        assert result.refund_ngwee == 0
        assert result.escrow_release_ngwee == 0

    @patch("app.services.returns.lane2.execute_refund")
    def test_zero_value_item_is_refused_before_any_write(self, mock_execute: MagicMock) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=0,
            delivery_fee=10_000,
        )
        with pytest.raises(AppError) as exc:
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=True,
            )
        assert exc.value.code == "refund_amount_zero"
        assert fake.tables["returns"].rows == []
        mock_execute.assert_not_called()

    @patch("app.services.returns.lane2.execute_refund")
    def test_executed_amount_mismatch_is_a_hard_error(self, mock_execute: MagicMock) -> None:
        """If the executor pays anything but the full item price, fail loudly."""
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=165_000,  # the old fee-based figure
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={},
            created=True,
        )
        with pytest.raises(AppError) as exc:
            create_lane2_return(
                FakeServiceClient(fake),
                order_item_id=ORDER_ITEM_ID,
                customer_id=CUSTOMER_ID,
                unused_declared=True,
            )
        assert exc.value.code == "refund_mismatch"
        assert exc.value.details["expected_ngwee"] == 200_000

    @patch("app.services.returns.lane2.execute_refund")
    def test_switch_off_restores_fee_based_math(
        self, mock_execute: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("app.services.returns.lane2.CHANGE_OF_MIND_FULL_ITEM_REFUND", False)
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=165_000,
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={},
            created=True,
        )
        record = create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
            return_transport_ngwee=5_000,
        )
        assert record.fee_breakdown["refund_ngwee"] == 165_000
        assert mock_execute.call_args.kwargs["full_item_refund"] is False
        assert mock_execute.call_args.kwargs["return_transport_ngwee"] == 5_000

    def test_preview_matches_what_create_will_refund(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        shown = preview_breakdown(FakeServiceClient(fake), order_item_id=ORDER_ITEM_ID)
        assert shown == {
            "item": 200_000,
            "outbound_delivery": 0,
            "return_transport": 0,
            "restocking": 0,
            "refund_ngwee": 200_000,
        }


class TestPilotFullItemRefundWithCoupon:
    """A coupon order refunds what the buyer paid (item less coupon share), and the
    preview and post-execution check agree with it (issue #1633, Codex P2 on #1631)."""

    @staticmethod
    def _coupon_order(fake: FakeSupabaseClient) -> None:
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        fake.tables["orders"].rows[0]["coupon_discount_ngwee"] = 20_000
        fake.tables["orders"].rows[0]["coupon_funder"] = "vendor"

    def test_preview_shows_what_the_buyer_paid_for_the_item(self) -> None:
        fake = FakeSupabaseClient()
        self._coupon_order(fake)
        shown = preview_breakdown(FakeServiceClient(fake), order_item_id=ORDER_ITEM_ID)
        assert shown["item"] == 180_000
        assert shown["refund_ngwee"] == 180_000

    @patch("app.services.returns.lane2.execute_refund")
    def test_create_matches_executor_on_a_coupon_order(self, mock_execute: MagicMock) -> None:
        fake = FakeSupabaseClient()
        self._coupon_order(fake)
        mock_execute.return_value = RefundExecutionResult(
            refund_id="refund-1",
            order_id=ORDER_ID,
            lane=2,
            phase=RefundPhase.PRE_RELEASE,
            amount_ngwee=180_000,  # execute_refund pays item minus the coupon share
            payout_id="payout-1",
            lenco_reference="pay-ref",
            ledger_transaction_ids=("ledger-1",),
            breakdown={},
            created=True,
        )
        record = create_lane2_return(
            FakeServiceClient(fake),
            order_item_id=ORDER_ITEM_ID,
            customer_id=CUSTOMER_ID,
            unused_declared=True,
        )
        assert record.fee_breakdown["refund_ngwee"] == 180_000
        # The executor still receives the gross item and applies the share itself.
        assert mock_execute.call_args.kwargs["item_ngwee_override"] == 200_000

    def test_order_without_coupon_is_unchanged(self) -> None:
        fake = FakeSupabaseClient()
        _seed_eligible_order(
            fake,
            delivered_at=datetime.now(tz=UTC) - timedelta(hours=24),
            item_ngwee=200_000,
            delivery_fee=10_000,
        )
        shown = preview_breakdown(FakeServiceClient(fake), order_item_id=ORDER_ITEM_ID)
        assert shown["refund_ngwee"] == 200_000
