"""#1600 — hand-refund path for returns on cash (pay at the door) orders.

Accepting a return on a cash order must park it for a refund sent by hand (no payout,
no Lenco call, works while PAYOUTS_ENABLED is off). Mobile Money / card refunds keep
every existing guard. Postgres-free: Supabase is faked.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.admin_audit import get_admin_audit_recorder
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.services.returns import hand_refund as hand_refund_service
from app.services.returns import lane1 as lane1_service
from fastapi.testclient import TestClient
from tests.test_returns_lane1 import (
    ORDER_A_ID,
    ORDER_ITEM_A_ID,
    RETURN_A_ID,
    VENDOR_OWNER_A,
    FakeQuery,
    FakeSupabaseClient,
    _FakeServiceWrapper,
    _seed_fixture,
)

_REAL_ITEM_COMMISSION = hand_refund_service._item_commission_ngwee
ADMIN_ID = "99999999-9999-9999-9999-999999999999"
REFUND_CAP = 105_000


@pytest.fixture(autouse=True)
def _ledger_prereqs_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.returns.lane1._prepare_lane1_accept_ledger", lambda **_kwargs: None
    )


@pytest.fixture(autouse=True)
def _cash_collected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.returns.lane1._cod_cash_collected", lambda _order_id: True)


class _Ledger:
    """Stands in for the one database transaction (``post_transaction`` with its guard and
    follow-up SQL): it runs the real template for balance, then applies the effect the SQL
    has on the fake database. The SQL itself is covered by ``test_returns_hand_refund_pg``."""

    def __init__(self) -> None:
        self.posts: list[dict[str, Any]] = []
        self.fail = False
        self.fake: FakeSupabaseClient | None = None
        self.args: dict[str, Any] = {}
        self.recorded: dict[str, dict[str, Any]] = {}

    def post(self, **kwargs: Any) -> Any:
        from app.services.ledger.engine import LedgerError
        from app.services.ledger.templates import TEMPLATE_REGISTRY

        if self.fail:
            raise LedgerError("ledger post failed: down")
        key = kwargs["idempotency_key"]
        for earlier in self.posts:
            if earlier["idempotency_key"] == key:
                return MagicMock(id=earlier["id"], created=False)
        assert kwargs["precondition_sql"] and kwargs["followup_sql"]  # one transaction
        row = self.fake.tables["returns"].rows[0] if self.fake else {}
        if row.get("status") != "awaiting_hand_refund":
            raise LedgerError("ledger post failed: return_not_awaiting_hand_refund")
        template = kwargs["template"]
        skip = {"idempotency_key", "template", "order_id", "precondition_sql", "followup_sql"}
        event = {k: v for k, v in kwargs.items() if k not in skip}
        legs = TEMPLATE_REGISTRY[template](**event).legs
        kwargs["legs"] = legs
        kwargs["id"] = f"txn-{len(self.posts) + 1}"
        self.posts.append(kwargs)
        row["status"] = "completed"
        self.recorded[str(row["id"])] = {
            "amount_ngwee": self.args["amount_ngwee"],
            "reference": self.args["reference"].strip(),
            "refunded_on": self.args["refunded_on"].isoformat(),
            "msisdn": self.args["momo_number"],
            "recorded_by": self.args["admin_user_id"],
            "recorded_at": "2026-12-17T10:00:00+00:00",
        }
        return MagicMock(id=kwargs["id"], created=True)


@pytest.fixture(autouse=True)
def ledger(monkeypatch: pytest.MonkeyPatch) -> _Ledger:
    recorder = _Ledger()
    _LEDGER_HOLDER["ledger"] = recorder
    monkeypatch.setattr(
        "app.services.returns.hand_refund._fetch_transaction_by_idempotency_key",
        lambda key: "txn-delivery" if key.startswith("delivery-funding-") else None,
    )
    monkeypatch.setattr("app.services.returns.hand_refund.post_transaction", recorder.post)
    monkeypatch.setattr(
        "app.services.returns.hand_refund.ensure_vendor_ledger_accounts", lambda _v: 0
    )
    monkeypatch.setattr("app.services.returns.hand_refund._cod_cash_collected", lambda _o: True)
    monkeypatch.setattr(
        "app.services.returns.hand_refund._load_recorded",
        lambda return_id: recorder.recorded.get(return_id),
    )
    monkeypatch.setattr("app.services.returns.hand_refund._item_listing_id", lambda *_a: None)
    monkeypatch.setattr(
        "app.services.returns.hand_refund._item_commission_ngwee", lambda *_a, **_k: 10_000
    )
    monkeypatch.setattr(
        "app.services.payments.cod._load_cod_order",
        lambda _order_id: MagicMock(
            vendor_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            items_ngwee=100_000,
            collectable_ngwee=105_000,
            commission_snapshot={},
        ),
    )
    return recorder


_LEDGER_HOLDER: dict[str, _Ledger] = {}


@pytest.fixture(autouse=True)
def _payouts_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAYOUTS_ENABLED", raising=False)


def _recording_sql(scripts: list[str]) -> Callable[[str], Any]:
    def run(script: str) -> Any:
        scripts.append(script)
        return MagicMock(ok=True, rows=[], error=None)

    return run


_CURRENT_FAKE: list[FakeSupabaseClient] = []


@pytest.fixture(autouse=True)
def _park_on_the_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand-in for the locked SQL park step, applied to the in-memory fake.

    Same rules as ``park.py`` (the SQL itself is tested against Postgres): only a
    ``requested`` return moves; the delivery claim goes to it unless a sibling holds it or an
    earlier active refund already returned the delivery.
    """

    def park(*, return_id: str, order_id: str, wants_delivery: bool, item_ngwee: int) -> None:
        fake = _CURRENT_FAKE[-1]
        rows = fake.tables["returns"].rows
        row = next(r for r in rows if r["id"] == return_id)
        if row["status"] != "requested":
            raise AppError(code="return_transition_conflict", message="moved", http_status=409)
        claims = wants_delivery
        if claims and any(
            r["id"] != return_id and r.get("delivery_refund_order_id") == order_id for r in rows
        ):
            claims = False
        if claims and "refunds" in fake.tables:
            claims = not any(
                f.get("order_id") == order_id
                and f.get("status") in ("completed", "pending", "processing")
                and int((f.get("breakdown") or {}).get("delivery_fee_ngwee") or 0) > 0
                for f in fake.tables["refunds"].rows
            )
        row["status"] = "awaiting_hand_refund"
        if claims:
            row["delivery_refund_order_id"] = order_id
        elif wants_delivery:
            row["fee_breakdown"] = {
                **row["fee_breakdown"],
                "delivery_ngwee": 0,
                "total_ngwee": item_ngwee,
            }

    monkeypatch.setattr(lane1_service, "park_return_for_hand_refund", park)


def _seed_return(fake: FakeSupabaseClient, *, cod: bool, status: str = "requested") -> None:
    _CURRENT_FAKE.append(fake)
    _seed_fixture(fake, delivered_at=datetime.now(tz=UTC) - timedelta(hours=1))
    fake.tables["orders"].rows[0]["cod"] = cod
    fake.tables["returns"].rows.append(
        {
            "id": RETURN_A_ID,
            "order_item_id": ORDER_ITEM_A_ID,
            "lane": 1,
            "evidence_paths": [],
            "fee_breakdown": {
                "item_ngwee": 100_000,
                "delivery_ngwee": 5_000,
                "total_ngwee": REFUND_CAP,
            },
            "status": status,
        }
    )


def _accept(fake: FakeSupabaseClient) -> dict[str, Any]:
    return lane1_service.vendor_accept_lane1_return(
        _FakeServiceWrapper(fake), return_id=RETURN_A_ID, vendor_owner_id=VENDOR_OWNER_A
    )


@patch("app.services.returns.lane1.execute_refund")
def test_cod_accept_parks_for_hand_refund_with_payouts_off_and_no_payout(
    mock_execute_refund: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)

    result = _accept(fake)

    assert result["status"] == "awaiting_hand_refund"
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"
    mock_execute_refund.assert_not_called()
    assert not fake.tables["refunds"].rows if "refunds" in fake.tables else True  # no refund row


@patch("app.services.returns.lane1.execute_refund")
def test_non_cod_accept_is_still_refused_while_payouts_off(
    mock_execute_refund: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False)

    with pytest.raises(AppError) as caught:
        _accept(fake)

    assert caught.value.http_status == 409
    mock_execute_refund.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "requested"


@patch("app.services.returns.lane1.execute_refund")
def test_non_cod_accept_still_needs_a_verified_destination(
    mock_execute_refund: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PAYOUTS_ENABLED", "true")
    monkeypatch.setattr(
        "app.services.events.refund_jobs.load_customer_refund_destination",
        lambda *_a, **_k: None,
    )
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False)

    with pytest.raises(AppError) as caught:
        _accept(fake)

    assert caught.value.code == "refund.destination_unverified"
    mock_execute_refund.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "requested"


def test_order_lookup_selects_the_cod_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake ignores column lists, so pin that the real query asks for ``cod``."""
    seen: list[str] = []
    original = FakeQuery.select

    def spy(self: FakeQuery, columns: str, **kwargs: Any) -> FakeQuery:
        if self._parent is fake.tables["orders"]:
            seen.append(columns)
        return original(self, columns, **kwargs)

    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    monkeypatch.setattr(FakeQuery, "select", spy)

    _accept(fake)

    assert seen
    assert all("cod" in columns for columns in seen)


def test_second_accept_of_a_parked_cod_return_is_refused() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    _accept(fake)

    with pytest.raises(AppError) as caught:
        _accept(fake)

    assert caught.value.http_status == 409
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def _record(fake: FakeSupabaseClient, **overrides: Any) -> hand_refund_service.HandRefundRecord:
    args: dict[str, Any] = {
        "return_id": RETURN_A_ID,
        "amount_ngwee": REFUND_CAP,
        "reference": "MM-123456",
        "refunded_on": datetime.now(UTC).date(),
        "momo_number": "+260971234567",
        "admin_user_id": ADMIN_ID,
    }
    args.update(overrides)
    _LEDGER_HOLDER["ledger"].fake = fake
    _LEDGER_HOLDER["ledger"].args = args
    return hand_refund_service.record_hand_refund(_FakeServiceWrapper(fake), **args)


def test_record_hand_refund_completes_and_reports_who_amount_reference_time() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    result = _record(fake, reference="  MM-123456 ")

    assert result.status == "completed"
    assert result.replayed is False
    assert (result.amount_ngwee, result.reference) == (REFUND_CAP, "MM-123456")
    assert result.recorded_by == ADMIN_ID
    assert result.momo_number == "+260971234567"
    assert result.refunded_on == datetime.now(UTC).date().isoformat()
    assert result.recorded_at
    assert fake.tables["returns"].rows[0]["status"] == "completed"
    # The payer's number and reference are never written to the returns table.
    assert not [k for k in fake.tables["returns"].rows[0] if k.startswith("hand_refund")]


def _coupon_return(fake: FakeSupabaseClient, *, funder: str) -> None:
    """Change of mind on a cash order: item 100,000, shop-funded coupon share 20,000."""
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    fake.tables["returns"].rows[0]["fee_breakdown"] = {
        "item_ngwee": 80_000,
        "delivery_ngwee": 0,
        "total_ngwee": 80_000,
    }
    order = fake.tables["orders"].rows[0]
    order["coupon_discount_ngwee"] = 20_000
    order["coupon_funder"] = funder


def test_record_after_a_coupon_splits_the_amount_the_buyer_paid(
    ledger: _Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The parked total is the item less its coupon share; the split must add up to it."""
    seen: list[int] = []

    def commission(*_a: Any, item_ngwee: int, **_k: Any) -> int:
        seen.append(item_ngwee)
        return 8_000

    monkeypatch.setattr("app.services.returns.hand_refund._item_commission_ngwee", commission)
    fake = FakeSupabaseClient()
    _coupon_return(fake, funder="vendor")

    result = _record(fake, amount_ngwee=80_000)

    assert result.status == "completed"
    # Commission is looked up on the discounted line it was charged on, not the gross price.
    assert seen == [80_000]
    post = ledger.posts[0]
    assert post["vendor_net_ngwee"] == 72_000
    assert post["commission_ngwee"] == 8_000
    assert post["delivery_ngwee"] == 0
    assert 72_000 + 8_000 == 80_000


def test_record_after_a_platform_funded_coupon_is_refused_not_guessed(
    ledger: _Ledger,
) -> None:
    fake = FakeSupabaseClient()
    _coupon_return(fake, funder="platform")

    with pytest.raises(AppError) as caught:
        _record(fake, amount_ngwee=80_000)

    assert caught.value.code == "hand_refund_breakdown_mismatch"
    assert ledger.posts == []
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


@pytest.mark.parametrize("amount", [0, -5, REFUND_CAP + 1])
def test_record_hand_refund_rejects_bad_amounts(amount: int, ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _record(fake, amount_ngwee=amount)

    assert caught.value.code == "hand_refund_amount_invalid"
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"
    assert ledger.posts == []


@pytest.mark.parametrize("reference", ["", "   ", "x" * 121, "--", "..."])
def test_record_hand_refund_rejects_bad_reference(reference: str) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _record(fake, reference=reference)

    assert caught.value.http_status == 422
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def test_record_hand_refund_rejects_future_date_and_bad_number() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError):
        _record(fake, refunded_on=datetime.now(UTC).date() + timedelta(days=1))
    with pytest.raises(AppError):
        _record(fake, momo_number="0971234567")

    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


@pytest.mark.parametrize("status", ["requested", "approved", "rejected"])
def test_record_hand_refund_only_from_awaiting_status(status: str) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status=status)

    with pytest.raises(AppError) as caught:
        _record(fake)

    assert caught.value.code == "return_not_awaiting_hand_refund"
    assert caught.value.http_status == 409
    assert fake.tables["returns"].rows[0]["status"] == status


def test_identical_retry_of_a_recorded_refund_succeeds_and_posts_once(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    first = _record(fake)

    again = _record(fake)

    assert (first.replayed, again.replayed) == (False, True)
    assert again.status == "completed"
    assert len(ledger.posts) == 1


def test_conflicting_retry_of_a_recorded_refund_is_a_409(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    _record(fake, reference="FIRST")

    with pytest.raises(AppError) as caught:
        _record(fake, reference="SECOND")

    assert (caught.value.code, caught.value.http_status) == ("hand_refund_conflict", 409)
    assert len(ledger.posts) == 1


def test_a_completed_return_with_no_record_is_a_conflict_not_a_success() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="completed")

    with pytest.raises(AppError) as caught:
        _record(fake)

    assert caught.value.http_status == 409


def test_the_other_admin_finishing_first_is_a_success_for_an_identical_request(
    ledger: _Ledger,
) -> None:
    """Two admins submit the same record: the loser's transaction finds the return already
    completed and reports the winner's record instead of failing."""
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    real_post = ledger.post

    def lose_the_race(**kwargs: Any) -> Any:
        winner = dict(ledger.args)
        fake.tables["returns"].rows[0]["status"] = "completed"
        ledger.recorded[RETURN_A_ID] = {
            "amount_ngwee": winner["amount_ngwee"],
            "reference": winner["reference"],
            "refunded_on": winner["refunded_on"].isoformat(),
            "msisdn": winner["momo_number"],
            "recorded_by": winner["admin_user_id"],
            "recorded_at": "2026-12-17T10:00:00+00:00",
        }
        return real_post(**kwargs)

    with patch.object(hand_refund_service, "post_transaction", lose_the_race):
        result = _record(fake)

    assert result.replayed is True
    assert ledger.posts == []


def test_list_awaiting_hand_refunds_shows_only_parked_returns() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    rows = hand_refund_service.list_awaiting_hand_refunds(_FakeServiceWrapper(fake))

    assert [(r["id"], r["order_id"], r["refund_ngwee"]) for r in rows] == [
        (RETURN_A_ID, ORDER_A_ID, REFUND_CAP)
    ]
    fake.tables["returns"].rows[0]["status"] = "completed"
    assert hand_refund_service.list_awaiting_hand_refunds(_FakeServiceWrapper(fake)) == []


def _admin_client(fake: FakeSupabaseClient, recorder: MagicMock, roles: frozenset[str]) -> Any:
    app = create_app()

    async def user() -> CurrentUser:
        return CurrentUser(id=ADMIN_ID, roles=roles, token="t")

    app.dependency_overrides[get_current_user] = user
    app.dependency_overrides[get_supabase_client] = lambda: _FakeServiceWrapper(fake)
    app.dependency_overrides[get_admin_audit_recorder] = lambda: recorder
    return TestClient(app, raise_server_exceptions=False)


def test_admin_endpoint_records_audit_with_actor_amount_reference() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    recorder = MagicMock()
    recorder.request_id = "req-9"
    _LEDGER_HOLDER["ledger"].fake = fake
    _LEDGER_HOLDER["ledger"].args = {
        "amount_ngwee": REFUND_CAP,
        "reference": "MM-9",
        "refunded_on": datetime.now(UTC).date(),
        "momo_number": "+260971234567",
        "admin_user_id": ADMIN_ID,
    }
    client = _admin_client(fake, recorder, frozenset({"admin"}))

    response = client.post(
        f"/admin/returns/{RETURN_A_ID}/hand-refund",
        json={
            "amount_ngwee": REFUND_CAP,
            "reference": "MM-9",
            "refunded_on": datetime.now(UTC).date().isoformat(),
            "momo_number": "+260971234567",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert body["hand_refund_recorded_by"] == ADMIN_ID
    assert body["hand_refund_ngwee"] == REFUND_CAP
    assert body["hand_refund_reference"] == "MM-9"
    # The audit row is written inside the money transaction; the route only confirms it.
    recorder.mark_recorded.assert_called_once()
    recorder.record.assert_not_called()


def test_admin_endpoint_refuses_a_non_admin() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    recorder = MagicMock()
    client = _admin_client(fake, recorder, frozenset({"vendor"}))

    response = client.post(
        f"/admin/returns/{RETURN_A_ID}/hand-refund",
        json={
            "amount_ngwee": 100_000,
            "reference": "MM-9",
            "refunded_on": datetime.now(UTC).date().isoformat(),
            "momo_number": "+260971234567",
        },
    )

    assert response.status_code in {401, 403}
    recorder.record.assert_not_called()
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def test_cod_accept_refused_when_cash_was_never_collected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.returns.lane1._cod_cash_collected", lambda _order_id: False)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)

    with pytest.raises(AppError) as caught:
        _accept(fake)

    assert caught.value.code == "cod_not_collected"
    assert fake.tables["returns"].rows[0]["status"] == "requested"


@pytest.mark.parametrize("status", ["awaiting_hand_refund", "completed"])
def test_new_return_for_an_item_already_parked_or_refunded_is_refused(status: str) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status=status)
    fake.tables["returns"].rows[0]["fee_breakdown"] = {}

    with pytest.raises(AppError) as caught:
        lane1_service.create_lane1_return(
            _FakeServiceWrapper(fake),
            customer_id="11111111-1111-1111-1111-111111111111",
            order_item_id=ORDER_ITEM_A_ID,
            evidence_paths=[
                f"orders/11111111-1111-1111-1111-111111111111/{ORDER_A_ID}/evidence-1.jpg"
            ],
        )

    assert caught.value.http_status in {409, 422}
    assert len(fake.tables["returns"].rows) == 1


# --- change-of-mind (lane 2) on a cash order: item price only, by hand -----------------


def _lane2_cod(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> None:
    from app.services.returns import lane2

    monkeypatch.setattr(
        lane2, "check_eligibility", lambda *_a, **_k: lane2.Lane2Eligibility(eligible=True)
    )
    monkeypatch.setattr(
        lane2,
        "_load_order_item_context",
        lambda *_a, **_k: fake.tables["order_items"].rows[0],
    )
    monkeypatch.setattr(lane2, "_load_order", lambda *_a, **_k: fake.tables["orders"].rows[0])


def _create_lane2(fake: FakeSupabaseClient) -> Any:
    from app.services.returns import lane2

    return lane2.create_lane2_return(
        _FakeServiceWrapper(fake),
        order_item_id=ORDER_ITEM_A_ID,
        customer_id="11111111-1111-1111-1111-111111111111",
        unused_declared=True,
    )


@patch("app.services.returns.lane2.execute_refund")
def test_changed_mind_on_cash_order_refunds_item_only_by_hand(
    mock_execute_refund: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.returns.lane2._cod_cash_collected", lambda _o: True)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    fake.tables["returns"].rows.clear()
    _lane2_cod(monkeypatch, fake)

    record = _create_lane2(fake)

    mock_execute_refund.assert_not_called()
    row = fake.tables["returns"].rows[0]
    assert row["status"] == "awaiting_hand_refund"
    assert row["lane"] == 2
    # Item price only (100_000); the 5_000 delivery fee is NOT refunded.
    assert row["fee_breakdown"]["total_ngwee"] == 100_000
    assert row["fee_breakdown"]["delivery_ngwee"] == 0
    assert record.refund is None


@patch("app.services.returns.lane2.execute_refund")
def test_changed_mind_on_cash_order_refunds_what_was_paid_for_the_item_after_a_coupon(
    mock_execute_refund: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Same figure the card path refunds (item less its coupon share), never the gross price."""
    monkeypatch.setattr("app.services.returns.lane2._cod_cash_collected", lambda _o: True)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    fake.tables["returns"].rows.clear()
    order = fake.tables["orders"].rows[0]
    order["coupon_discount_ngwee"] = 20_000
    order["coupon_funder"] = "vendor"
    _lane2_cod(monkeypatch, fake)

    _create_lane2(fake)

    mock_execute_refund.assert_not_called()
    row = fake.tables["returns"].rows[0]
    assert row["fee_breakdown"]["total_ngwee"] == 80_000
    assert row["fee_breakdown"]["delivery_ngwee"] == 0


def test_changed_mind_on_cash_order_needs_collected_cash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.returns.lane2._cod_cash_collected", lambda _o: False)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    fake.tables["returns"].rows.clear()
    _lane2_cod(monkeypatch, fake)

    with pytest.raises(AppError) as caught:
        _create_lane2(fake)

    assert caught.value.code == "cod_not_collected"
    assert fake.tables["returns"].rows == []


def test_changed_mind_on_cash_order_cannot_double_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.services.returns.lane2._cod_cash_collected", lambda _o: True)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    _lane2_cod(monkeypatch, fake)

    with pytest.raises(AppError) as caught:
        _create_lane2(fake)

    assert caught.value.http_status == 409
    assert len(fake.tables["returns"].rows) == 1


def test_buyer_sees_own_return_status_and_not_someone_elses() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    mine = lane1_service.list_customer_returns_for_order(
        _FakeServiceWrapper(fake),
        order_id=ORDER_A_ID,
        customer_id="11111111-1111-1111-1111-111111111111",
    )

    assert [(r["status"], r["refund_ngwee"]) for r in mine] == [
        ("awaiting_hand_refund", REFUND_CAP)
    ]
    with pytest.raises(AppError) as caught:
        lane1_service.list_customer_returns_for_order(
            _FakeServiceWrapper(fake),
            order_id=ORDER_A_ID,
            customer_id="22222222-2222-2222-2222-222222222222",
        )
    assert caught.value.http_status == 404


# --- ledger (King, 16 Dec): shop gives back its net, Convergeo absorbs the rest -------------


def _legs_by_account(post: dict[str, Any]) -> dict[str, int]:
    return {leg.account.kind: leg.amount_ngwee for leg in post["legs"]}


def test_shop_fault_hand_refund_posts_a_balanced_entry_and_never_touches_escrow(
    ledger: _Ledger,
) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    _record(fake)

    assert len(ledger.posts) == 1
    post = ledger.posts[0]
    assert post["idempotency_key"] == f"return-{RETURN_A_ID}-hand-refund"
    legs = _legs_by_account(post)
    # Shop gives back net (90k) only; Convergeo absorbs commission (10k) + delivery (5k).
    assert legs == {
        "vendor_payable": 90_000,
        "commission_revenue": 10_000,
        "delivery_revenue": 5_000,
        "platform_cash": -105_000,
    }
    assert sum(legs.values()) == 0
    assert "escrow" not in legs


def test_changed_mind_hand_refund_is_item_only(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    stored = fake.tables["returns"].rows[0]
    stored["lane"] = 2
    stored["fee_breakdown"] = {"item_ngwee": 100_000, "delivery_ngwee": 0, "total_ngwee": 100_000}

    _record(fake, amount_ngwee=100_000)

    assert _legs_by_account(ledger.posts[0]) == {
        "vendor_payable": 90_000,
        "commission_revenue": 10_000,
        "platform_cash": -100_000,
    }


def test_part_refund_is_refused_and_posts_nothing(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _record(fake, amount_ngwee=REFUND_CAP - 1)

    assert caught.value.code == "hand_refund_amount_mismatch"
    assert ledger.posts == []
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def test_double_record_posts_the_ledger_once(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    _record(fake, reference="FIRST")

    with pytest.raises(AppError):
        _record(fake, reference="SECOND")

    assert len(ledger.posts) == 1


def test_ledger_failure_records_nothing(ledger: _Ledger) -> None:
    ledger.fail = True
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _record(fake)

    assert caught.value.http_status == 503
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"
    assert fake.tables["returns"].rows[0].get("hand_refund_ngwee") is None


def test_hand_refund_needs_collected_cash(monkeypatch: pytest.MonkeyPatch, ledger: _Ledger) -> None:
    monkeypatch.setattr("app.services.returns.hand_refund._cod_cash_collected", lambda _o: False)
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _record(fake)

    assert caught.value.code == "cod_not_collected"
    assert ledger.posts == []


def test_hand_refund_template_rejects_unbalanced_or_empty() -> None:
    from app.services.ledger.templates import hand_refund

    with pytest.raises(ValueError):
        hand_refund(vendor_id=VENDOR_ID, vendor_net_ngwee=0, commission_ngwee=0)
    legs = hand_refund(vendor_id=VENDOR_ID, vendor_net_ngwee=1, commission_ngwee=0).legs
    assert sum(leg.amount_ngwee for leg in legs) == 0


VENDOR_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


# --- freeze + negative balance (refund after payout) -----------------------------------


def test_open_return_freezes_that_orders_earnings_from_payout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.payouts import eligibility

    monkeypatch.setattr(eligibility, "vendor_payable_balance_ngwee", lambda _v: -90_000)
    monkeypatch.setattr(eligibility, "_reserved_payout_ngwee", lambda *_a: 0)
    monkeypatch.setattr(eligibility, "frozen_by_open_returns_ngwee", lambda _v: 90_000)

    snapshot = eligibility.compute_eligibility(MagicMock(), VENDOR_ID)

    assert snapshot.released_balance_ngwee == 90_000
    assert snapshot.available_ngwee == 0


def test_refund_after_payout_leaves_negative_balance_offset_against_next_payouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.payouts import eligibility

    # Already paid out; the hand refund debited vendor_payable by 90k: balance +90k.
    monkeypatch.setattr(eligibility, "vendor_payable_balance_ngwee", lambda _v: 90_000)
    monkeypatch.setattr(eligibility, "_reserved_payout_ngwee", lambda *_a: 0)
    assert eligibility.compute_eligibility(MagicMock(), VENDOR_ID).available_ngwee == 0
    # The next 150k earning is first used to clear the 90k the shop owes.
    monkeypatch.setattr(eligibility, "vendor_payable_balance_ngwee", lambda _v: 90_000 - 150_000)
    assert eligibility.compute_eligibility(MagicMock(), VENDOR_ID).available_ngwee == 60_000


def test_freeze_sql_covers_every_open_status_and_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.ledger.engine import LedgerError
    from app.services.payouts import return_freeze

    sql = return_freeze.frozen_by_open_returns_sql("'v'::uuid")
    for status in ("requested", "approved", "awaiting_hand_refund"):
        assert f"'{status}'" in sql
    assert "'rejected'" not in sql
    # 'completed' appears only as a refund status (a refund exists), never as an open return.
    assert "r.status IN ('requested', 'approved', 'awaiting_hand_refund')" in sql

    monkeypatch.setattr(
        return_freeze,
        "run_sql_script",
        lambda _s: MagicMock(ok=False, rows=[], error="db down"),
    )
    with pytest.raises(LedgerError):
        return_freeze.frozen_by_open_returns_ngwee(VENDOR_ID)


# ---- delivery fee refunded once per order, and admin cancel ----


def test_accept_claims_the_orders_delivery_fee() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)

    _accept(fake)

    row = fake.tables["returns"].rows[0]
    assert row["delivery_refund_order_id"] == ORDER_A_ID
    assert row["fee_breakdown"]["delivery_ngwee"] == 5_000


def test_accept_does_not_claim_delivery_an_earlier_refund_already_returned() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    fake.tables.setdefault("refunds", type(fake.tables["returns"])()).rows.append(
        {
            "id": "earlier",
            "order_id": ORDER_A_ID,
            "source_key": "dispute-earlier",
            "status": "completed",
            "breakdown": {"delivery_fee_ngwee": 5_000},
        }
    )

    _accept(fake)

    row = fake.tables["returns"].rows[0]
    assert row.get("delivery_refund_order_id") is None
    assert row["fee_breakdown"]["delivery_ngwee"] == 0
    assert row["fee_breakdown"]["total_ngwee"] < 105_000  # item only


def test_accept_hands_the_claim_decision_to_the_locked_database_step() -> None:
    """The delivery claim is not decided in Python: the park step does it under the order lock
    (its real SQL, including the races, is covered by tests/test_returns_hand_refund_pg.py)."""
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    seen: list[dict[str, Any]] = []

    def spy(**kwargs: Any) -> None:
        seen.append(kwargs)
        raise AppError(code="return_transition_conflict", message="moved", http_status=409)

    with patch.object(lane1_service, "park_return_for_hand_refund", spy):
        with pytest.raises(AppError) as caught:
            _accept(fake)

    assert caught.value.http_status == 409
    assert seen == [
        {
            "return_id": RETURN_A_ID,
            "order_id": ORDER_A_ID,
            "wants_delivery": True,
            "item_ngwee": 100_000,
        }
    ]
    assert fake.tables["returns"].rows[0]["status"] == "requested"


def _cancel(fake: FakeSupabaseClient, **overrides: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "return_id": RETURN_A_ID,
        "reason": "Item never came back",
        "admin_user_id": ADMIN_ID,
        "request_id": "req-c",
    }
    args.update(overrides)
    return hand_refund_service.cancel_hand_refund(_FakeServiceWrapper(fake), **args)


def test_cancel_runs_one_database_transaction_with_the_audit_inside(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts: list[str] = []
    monkeypatch.setattr(
        hand_refund_service,
        "run_sql_script",
        _recording_sql(scripts),
    )
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    result = _cancel(fake)

    assert result["after"]["status"] == "rejected"
    assert len(scripts) == 1
    script = scripts[0]
    assert "order_escrow" in script and "INSERT INTO public.audit_log" in script
    assert "hand_refund_cancelled" in script and "delivery_refund_order_id" in script


def test_cancel_database_conflict_is_a_409(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        hand_refund_service,
        "run_sql_script",
        lambda _s: MagicMock(ok=False, rows=[], error="return_transition_conflict"),
    )
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _cancel(fake)

    assert caught.value.http_status == 409


def test_cancel_database_outage_is_a_503_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        hand_refund_service,
        "run_sql_script",
        lambda _s: MagicMock(ok=False, rows=[], error="connection refused"),
    )
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _cancel(fake)

    assert caught.value.http_status == 503
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


@pytest.mark.parametrize("status", ["rejected", "completed"])
def test_cancel_hand_refund_only_from_open_statuses(status: str) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status=status)

    with pytest.raises(AppError) as caught:
        _cancel(fake, reason="x")

    assert caught.value.code == "return_not_awaiting_hand_refund"
    assert fake.tables["returns"].rows[0]["status"] == status


@pytest.mark.parametrize("status", ["requested", "approved"])
def test_a_paid_order_return_is_closed_only_with_a_failed_refund_behind_it(
    status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A paid-order return is owned by its automatic refund. The close route reaches the
    database step with ``require_failed_refund`` so only one whose refund failed can go."""
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status=status)
    seen: dict[str, Any] = {}

    def fake_close(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"before": {}, "after": {}}

    monkeypatch.setattr(hand_refund_service, "_cancel_in_db", fake_close)
    _cancel(fake, reason="refund failed")

    assert seen["require_failed_refund"] is True
    assert seen["prior_status"] == status


def test_a_cash_return_close_does_not_need_a_failed_refund(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    seen: dict[str, Any] = {}

    def fake_close(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"before": {}, "after": {}}

    monkeypatch.setattr(hand_refund_service, "_cancel_in_db", fake_close)
    _cancel(fake)

    assert seen["require_failed_refund"] is False


def test_the_close_script_requires_a_failed_refund_for_a_paid_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts: list[str] = []
    monkeypatch.setattr(hand_refund_service, "run_sql_script", _recording_sql(scripts))
    for flag in (True, False):
        hand_refund_service._cancel_in_db(
            return_id=RETURN_A_ID,
            order_id=ORDER_A_ID,
            reason="r",
            admin_user_id=ADMIN_ID,
            request_id=None,
            require_failed_refund=flag,
        )
    assert "(true AND NOT EXISTS" in scripts[0]
    assert "(false AND NOT EXISTS" in scripts[1]


def test_list_failed_refund_returns_shows_open_returns_with_nothing_live_behind_them() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="approved")
    refunds = fake.tables.setdefault("refunds", type(fake.tables["returns"])())
    refunds.rows.append(
        {
            "id": "r1",
            "order_id": ORDER_A_ID,
            "source_key": f"return-{RETURN_A_ID}-refund",
            "status": "failed",
        }
    )

    rows = hand_refund_service.list_failed_refund_returns(_FakeServiceWrapper(fake))
    assert [r["id"] for r in rows] == [RETURN_A_ID]

    refunds.rows.append(
        {
            "id": "r2",
            "order_id": ORDER_A_ID,
            "source_key": f"return-{RETURN_A_ID}-refund",
            "status": "processing",
        }
    )
    assert hand_refund_service.list_failed_refund_returns(_FakeServiceWrapper(fake)) == []


def test_list_failed_refund_returns_skips_an_ambiguous_failure() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="approved")
    fake.tables.setdefault("refunds", type(fake.tables["returns"])()).rows.append(
        {
            "id": "r1",
            "order_id": ORDER_A_ID,
            "source_key": f"return-{RETURN_A_ID}-refund",
            "status": "failed",
            "breakdown": {"ledger_reversal": "manual_review_ambiguous_failure"},
        }
    )
    assert hand_refund_service.list_failed_refund_returns(_FakeServiceWrapper(fake)) == []


def test_list_failed_refund_returns_skips_returns_that_are_no_longer_open() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="rejected")
    fake.tables.setdefault("refunds", type(fake.tables["returns"])()).rows.append(
        {
            "id": "r1",
            "order_id": ORDER_A_ID,
            "source_key": f"return-{RETURN_A_ID}",
            "status": "failed",
        }
    )
    assert hand_refund_service.list_failed_refund_returns(_FakeServiceWrapper(fake)) == []


@pytest.mark.parametrize("status", ["requested", "approved"])
def test_a_stuck_cash_return_goes_to_the_database_close(
    status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status=status)
    seen: dict[str, Any] = {}

    def fake_close(**kwargs: Any) -> dict[str, Any]:
        seen.update(kwargs)
        return {"before": {}, "after": {}}

    monkeypatch.setattr(hand_refund_service, "_cancel_in_db", fake_close)

    _cancel(fake, reason="refund never ran")

    assert seen["prior_status"] == status


def test_record_after_cancel_is_refused(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="rejected")

    with pytest.raises(AppError):
        _record(fake)
    assert ledger.posts == []


def test_cancel_needs_a_reason() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")

    with pytest.raises(AppError) as caught:
        _cancel(fake, reason="   ")

    assert caught.value.http_status == 422
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def test_cancelled_return_no_longer_freezes_the_order() -> None:
    from app.services.payouts.return_freeze import OPEN_RETURN_STATUSES

    assert "rejected" not in OPEN_RETURN_STATUSES
    assert "awaiting_hand_refund" in OPEN_RETURN_STATUSES


def test_admin_cancel_endpoint_audits_inside_the_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scripts: list[str] = []
    monkeypatch.setattr(
        hand_refund_service,
        "run_sql_script",
        _recording_sql(scripts),
    )
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    recorder = MagicMock()
    recorder.request_id = "req-c"
    client = _admin_client(fake, recorder, frozenset({"admin"}))

    response = client.post(
        f"/admin/returns/{RETURN_A_ID}/cancel-hand-refund", json={"reason": "No item returned"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    recorder.mark_recorded.assert_called_once()
    assert "No item returned" in scripts[0] and ADMIN_ID in scripts[0]


def test_admin_cancel_endpoint_refuses_a_non_admin() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    client = _admin_client(fake, MagicMock(), frozenset({"vendor"}))

    response = client.post(f"/admin/returns/{RETURN_A_ID}/cancel-hand-refund", json={"reason": "x"})

    assert response.status_code in (401, 403)
    assert fake.tables["returns"].rows[0]["status"] == "awaiting_hand_refund"


def test_ledger_failure_releases_the_claim_so_the_admin_can_retry(ledger: _Ledger) -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    ledger.fail = True
    with pytest.raises(AppError):
        _record(fake)
    row = fake.tables["returns"].rows[0]
    assert row["status"] == "awaiting_hand_refund"
    assert row.get("hand_refund_recorded_at") is None
    ledger.fail = False
    _record(fake)
    assert fake.tables["returns"].rows[0]["status"] == "completed"


def test_only_the_one_live_return_index_is_read_as_a_duplicate_return() -> None:
    assert not lane1_service._is_unique_violation(RuntimeError("23505 some_other_idx"))
    assert lane1_service._is_unique_violation(
        RuntimeError('violates unique constraint "returns_one_live_per_item_uidx"')
    )


# ---- shop-funded free delivery (King, 16 Dec) ----


def _seed_free_delivery(fake: FakeSupabaseClient, *, lane: int, claimed: bool) -> None:
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    order = fake.tables["orders"].rows[0]
    order.update(
        {"delivery_funding": "vendor", "delivery_funded_ngwee": 5_000, "fulfilment": "delivery"}
    )
    stored = fake.tables["returns"].rows[0]
    stored["lane"] = lane
    stored["fee_breakdown"] = {"item_ngwee": 100_000, "delivery_ngwee": 0, "total_ngwee": 100_000}
    if claimed:
        stored["delivery_refund_order_id"] = ORDER_A_ID


def test_shop_fault_on_free_delivery_gives_the_shop_its_delivery_charge_back(
    ledger: _Ledger,
) -> None:
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=1, claimed=True)

    _record(fake, amount_ngwee=100_000)

    legs = _legs_by_account(ledger.posts[0])
    # Shop takes back 90k but gets its 5k delivery charge returned: net 85k. Convergeo
    # absorbs commission 10k + the 5k delivery. Cash out is the item price only.
    assert legs == {
        "vendor_payable": 85_000,
        "commission_revenue": 10_000,
        "delivery_revenue": 5_000,
        "platform_cash": -100_000,
    }
    assert sum(legs.values()) == 0


def test_change_of_mind_on_free_delivery_does_not_reverse_the_delivery_charge(
    ledger: _Ledger,
) -> None:
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=2, claimed=False)

    _record(fake, amount_ngwee=100_000)

    assert _legs_by_account(ledger.posts[0]) == {
        "vendor_payable": 90_000,
        "commission_revenue": 10_000,
        "platform_cash": -100_000,
    }


def test_free_delivery_charge_is_returned_once_per_order(ledger: _Ledger) -> None:
    """Only the return holding the order's delivery claim gets the credit."""
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=1, claimed=False)  # lost the claim to a sibling

    _record(fake, amount_ngwee=100_000)

    assert _legs_by_account(ledger.posts[0])["vendor_payable"] == 90_000


def test_the_reversal_is_one_switch_in_the_policy_module(
    ledger: _Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.returns import hand_refund_policy

    monkeypatch.setattr(hand_refund_policy, "SHOP_FAULT_REVERSES_SHOP_FUNDED_DELIVERY", False)
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=1, claimed=True)

    _record(fake, amount_ngwee=100_000)

    assert _legs_by_account(ledger.posts[0])["vendor_payable"] == 90_000


def test_accepting_a_free_delivery_return_claims_the_orders_delivery() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    fake.tables["orders"].rows[0].update(
        {"delivery_funding": "vendor", "delivery_funded_ngwee": 5_000, "fulfilment": "delivery"}
    )
    fake.tables["returns"].rows[0]["fee_breakdown"] = {
        "item_ngwee": 100_000,
        "delivery_ngwee": 0,
        "total_ngwee": 100_000,
    }

    _accept(fake)

    assert fake.tables["returns"].rows[0]["delivery_refund_order_id"] == ORDER_A_ID


def test_hand_refund_template_credit_stays_balanced() -> None:
    from app.services.ledger.templates import hand_refund

    result = hand_refund(
        vendor_id="v",
        vendor_net_ngwee=90_000,
        commission_ngwee=10_000,
        shop_delivery_credit_ngwee=5_000,
    )
    assert sum(leg.amount_ngwee for leg in result.legs) == 0


def test_no_credit_when_the_shops_delivery_charge_was_never_booked(
    ledger: _Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "app.services.returns.hand_refund._fetch_transaction_by_idempotency_key", lambda _k: None
    )
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=1, claimed=True)

    _record(fake, amount_ngwee=100_000)

    assert _legs_by_account(ledger.posts[0])["vendor_payable"] == 90_000


def test_charge_lookup_failure_records_nothing(
    ledger: _Ledger, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_k: str) -> str:
        raise RuntimeError("db down")

    monkeypatch.setattr(
        "app.services.returns.hand_refund._fetch_transaction_by_idempotency_key", boom
    )
    fake = FakeSupabaseClient()
    _seed_free_delivery(fake, lane=1, claimed=True)

    with pytest.raises(AppError) as caught:
        _record(fake, amount_ngwee=100_000)

    assert caught.value.http_status == 503
    assert ledger.posts == []
    assert fake.tables["returns"].rows[0].get("hand_refund_recorded_at") is None


# ---- Codex review fixes: purchase-time commission, cash-return resume, refund guard ----


def _snapshot(*lines: tuple[str, int, int]) -> dict[str, Any]:
    return {
        "lines": [
            {
                "listing_id": listing,
                "category_key": "electronics",
                "rate_bps": bps,
                "qty": 1,
                "unit_price_ngwee": total,
                "line_total_ngwee": total,
                "wholesale": False,
            }
            for listing, total, bps in lines
        ]
    }


def test_item_commission_is_its_own_purchase_time_line_not_a_share_of_the_order() -> None:
    # Two lines at different rates: the cheap one at 5%, the dear one at 20%.
    snap = _snapshot(("l-cheap", 100_000, 500), ("l-dear", 300_000, 2000))
    real = _REAL_ITEM_COMMISSION

    cheap = real(snap, listing_id="l-cheap", item_ngwee=100_000)
    dear = real(snap, listing_id="l-dear", item_ngwee=300_000)

    assert (cheap, dear) == (5_000, 60_000)
    # A pro-rata split of the 65k order commission would have charged 16_250 / 48_750.


def test_item_commission_refused_when_the_item_matches_no_single_line() -> None:
    real = _REAL_ITEM_COMMISSION
    snap = _snapshot(("l-a", 100_000, 500), ("l-b", 100_000, 2000))

    with pytest.raises(AppError) as unknown:
        real(snap, listing_id=None, item_ngwee=100_000)  # two equal lines, different rates
    with pytest.raises(AppError) as missing:
        real(snap, listing_id="l-a", item_ngwee=77_000)  # price no line has

    assert unknown.value.code == missing.value.code == "hand_refund_breakdown_mismatch"
    assert unknown.value.http_status == 409


def test_resuming_an_approved_cash_return_never_reaches_the_automatic_refund() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="approved")
    fake.tables["returns"].rows[0]["updated_at"] = (
        datetime.now(tz=UTC) - timedelta(hours=1)
    ).isoformat()

    with (
        patch("app.services.returns.lane1.execute_refund") as auto,
        patch("app.services.returns.lane1.load_verified_refund_destination") as destination,
        patch("app.services.returns.lane1.ensure_refund_allowed") as allowed,
    ):
        with pytest.raises(AppError) as caught:
            _accept(fake)

    assert caught.value.code in {"cod_return_manual_review", "return_resume_not_ready"}
    auto.assert_not_called()
    destination.assert_not_called()
    allowed.assert_not_called()


def test_execute_refund_refuses_any_return_refund_on_a_cash_order() -> None:
    from app.services.refunds import execute as refunds_execute

    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)

    with pytest.raises(AppError) as caught:
        refunds_execute.execute_refund(
            service_client=_FakeServiceWrapper(fake),
            order_id=ORDER_A_ID,
            lane=1,
            customer_momo="+260971234567",
            idempotency_key=f"return-{RETURN_A_ID}-refund",
        )

    assert caught.value.code == "cod_return_manual_review"


@pytest.mark.parametrize("key", ["dispute-abc-refund", "dispute-abc-partial", None])
def test_no_automatic_refund_of_any_kind_on_a_collected_cash_order(
    key: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.refunds import execute as refunds_execute

    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True)
    monkeypatch.setattr(refunds_execute, "_cod_cash_collected", lambda _o: True)
    monkeypatch.setattr(refunds_execute, "assert_customer_refund_allowed", lambda **_k: None)
    monkeypatch.setattr(
        refunds_execute, "assert_service_booking_not_consumed", lambda *_a, **_k: None
    )

    with pytest.raises(AppError) as caught:
        refunds_execute.execute_refund(
            service_client=_FakeServiceWrapper(fake),
            order_id=ORDER_A_ID,
            lane=1,
            customer_momo="+260971234567",
            idempotency_key=key,
        )

    assert caught.value.code == "cod_refund_by_hand"
    assert "payouts" not in fake.tables or fake.tables["payouts"].rows == []


def test_buyer_status_line_gets_the_refund_date_from_the_admin_only_table() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="completed")
    wrapper = _FakeServiceWrapper(fake)
    original = wrapper.client.table

    def table(name: str) -> Any:
        if name == "return_hand_refunds":
            return _Static([{"return_id": RETURN_A_ID, "refunded_on": "2026-12-17"}])
        return original(name)

    wrapper.client.table = table  # type: ignore[method-assign]
    rows = lane1_service.list_customer_returns_for_order(
        wrapper,
        order_id=ORDER_A_ID,
        customer_id="11111111-1111-1111-1111-111111111111",
    )

    assert rows[0]["hand_refund_date"] == "2026-12-17"


def _buyer_rows(fake: FakeSupabaseClient) -> list[dict[str, Any]]:
    return lane1_service.list_customer_returns_for_order(
        _FakeServiceWrapper(fake),
        order_id=ORDER_A_ID,
        customer_id="11111111-1111-1111-1111-111111111111",
    )


def _add_refund(fake: FakeSupabaseClient, *, source_key: str, status: str) -> None:
    refunds = fake.tables.setdefault("refunds", type(fake.tables["returns"])())
    refunds.rows.append({"order_id": ORDER_A_ID, "source_key": source_key, "status": status})


@pytest.mark.parametrize(
    ("refund_status", "shown"),
    [
        ("completed", "completed"),
        ("processing", "awaiting_hand_refund"),
        ("awaiting_payout", "awaiting_hand_refund"),
    ],
)
def test_an_online_return_is_shown_by_its_refund_not_as_still_waiting(
    refund_status: str, shown: str
) -> None:
    """Card and Mobile Money change-of-mind returns stay `requested` after refunding on the spot."""
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="requested")
    _add_refund(fake, source_key=f"return-{RETURN_A_ID}", status=refund_status)

    assert _buyer_rows(fake)[0]["status"] == shown


@pytest.mark.parametrize(
    ("refund_status", "shown"),
    [
        ("completed", "completed"),
        ("awaiting_payout", "awaiting_hand_refund"),
        ("processing", "awaiting_hand_refund"),
    ],
)
def test_a_lane1_return_marked_completed_is_refunded_only_once_the_refund_is(
    refund_status: str, shown: str
) -> None:
    """Shop accept marks the return completed while the payout is still pending."""
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="completed")
    _add_refund(fake, source_key=f"return-{RETURN_A_ID}-refund", status=refund_status)

    assert _buyer_rows(fake)[0]["status"] == shown


def test_a_completed_return_with_a_failed_refund_is_left_as_it_is() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="completed")
    _add_refund(fake, source_key=f"return-{RETURN_A_ID}-refund", status="failed")

    assert _buyer_rows(fake)[0]["status"] == "completed"


def test_a_requested_return_with_no_refund_still_reads_as_waiting() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="requested")
    _add_refund(fake, source_key=f"return-{RETURN_A_ID}", status="failed")

    assert _buyer_rows(fake)[0]["status"] == "requested"


def test_a_refund_for_another_return_does_not_change_this_one() -> None:
    fake = FakeSupabaseClient()
    _seed_return(fake, cod=False, status="requested")
    _add_refund(
        fake, source_key="return-99999999-9999-9999-9999-999999999999-refund", status="completed"
    )

    assert _buyer_rows(fake)[0]["status"] == "requested"


class _Static:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, *_a: Any, **_k: Any) -> _Static:
        return self

    def in_(self, *_a: Any, **_k: Any) -> _Static:
        return self

    def execute(self) -> Any:
        return MagicMock(data=self.rows)


def test_hand_refunds_count_against_the_paid_cap_of_a_cash_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services.refunds import execute as refunds_execute

    monkeypatch.setattr(refunds_execute, "_refunded_total_ngwee", lambda *_a: 0)
    monkeypatch.setattr(refunds_execute, "_paid_ceiling_ngwee", lambda *_a, **_k: 100_000)
    monkeypatch.setattr(refunds_execute, "_hand_refunded_ngwee", lambda *_a: 60_000)

    def check(order: dict[str, Any]) -> None:
        refunds_execute._assert_within_paid_cap(
            FakeSupabaseClient(),  # type: ignore[arg-type]
            order=order,
            order_id="o-1",
            new_refund_ngwee=50_000,
            new_promo_return_ngwee=0,
        )

    with pytest.raises(AppError) as caught:
        check({"cod": True})
    assert caught.value.code == "refund_exceeds_paid"
    check({"cod": False})  # a paid order never had a hand refund: unchanged


def test_hand_refund_dates_outside_the_last_year_are_refused(ledger: _Ledger) -> None:
    from datetime import timedelta

    fake = FakeSupabaseClient()
    _seed_return(fake, cod=True, status="awaiting_hand_refund")
    with pytest.raises(AppError) as caught:
        _record(fake, refunded_on=datetime.now(UTC).date() - timedelta(days=400))
    assert caught.value.http_status == 422
    assert ledger.posts == []
