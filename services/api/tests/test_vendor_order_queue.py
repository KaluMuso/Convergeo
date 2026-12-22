from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.vendor_order_queue import (
    OrderQueueItem,
    compute_takings_ngwee,
    compute_urgency,
    lusaka_day_bounds,
    sort_needs_action,
)
from fastapi.testclient import TestClient

USER_A_ID = "11111111-1111-1111-1111-111111111111"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ORDER_PLACED_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_CONFIRMED_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
ORDER_LATE_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
CHECKOUT_PLACED_ID = "c1111111-1111-1111-1111-111111111111"
CHECKOUT_CONFIRMED_ID = "c2222222-2222-2222-2222-222222222222"
CHECKOUT_LATE_ID = "c3333333-3333-3333-3333-333333333333"
TOKEN_A = "vendor-a-token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._range: list[tuple[str, str, Any]] = []
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None
        self._in_filter: tuple[str, list[Any]] | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._in_filter = (column, list(values))
        self._parent.in_calls.append(len(values))
        return self

    def gte(self, column: str, value: Any) -> FakeQuery:
        self._range.append(("gte", column, value))
        return self

    def lt(self, column: str, value: Any) -> FakeQuery:
        self._range.append(("lt", column, value))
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

    def execute(self) -> Any:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = str(uuid4())
            self._parent.rows.append(row)
            return _magic(data=[row], count=None)

        rows = self._filtered_rows()
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            return _magic(data=rows[0] if rows else None, count=len(rows))
        return _magic(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
        for op, column, value in self._range:
            bound = datetime.fromisoformat(str(value))
            if op == "gte":
                rows = [r for r in rows if datetime.fromisoformat(str(r[column])) >= bound]
            else:
                rows = [r for r in rows if datetime.fromisoformat(str(r[column])) < bound]
        if self._in_filter is not None:
            column, values = self._in_filter
            allowed = {str(value) for value in values}
            rows = [row for row in rows if str(row.get(column)) in allowed]
        return rows


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        # Size of every in_() list this table was queried with.
        self.in_calls: list[int] = []

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        return FakeQuery(self, []).select(columns, count=count)

    def insert(self, payload: dict[str, Any]) -> FakeQuery:
        return FakeQuery(self, []).insert(payload)


class FakeSupabaseClient:
    def __init__(self) -> None:
        self.tables: dict[str, FakeTable] = {
            "vendors": FakeTable(),
            "orders": FakeTable(),
            "order_items": FakeTable(),
            "order_events": FakeTable(),
            "payments": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _magic(**kwargs: Any) -> Any:
    from unittest.mock import MagicMock

    return MagicMock(**kwargs)


def _seed_vendor(
    fake: FakeSupabaseClient,
    *,
    archetype: str | None = None,
    business_archetype: str | None = None,
) -> None:
    row: dict[str, Any] = {
        "id": VENDOR_A_ID,
        "owner_user_id": USER_A_ID,
        "status": "active",
    }
    if archetype is not None:
        row["archetype"] = archetype
    if business_archetype is not None:
        row["business_archetype"] = business_archetype
    fake.tables["vendors"].rows.append(row)


def _seed_orders(fake: FakeSupabaseClient) -> None:
    fake.tables["orders"].rows.extend(
        [
            {
                "id": ORDER_PLACED_ID,
                "vendor_id": VENDOR_A_ID,
                "status": "placed",
                "fulfilment": "delivery",
                "delivery_fee_ngwee": 1_000,
                "created_at": "2026-07-10T10:00:00+00:00",
                "cod": False,
                "checkout_group_id": CHECKOUT_PLACED_ID,
            },
            {
                "id": ORDER_CONFIRMED_ID,
                "vendor_id": VENDOR_A_ID,
                "status": "confirmed",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 0,
                "created_at": "2026-07-10T08:00:00+00:00",
                "cod": False,
                "checkout_group_id": CHECKOUT_CONFIRMED_ID,
            },
            {
                "id": ORDER_LATE_ID,
                "vendor_id": VENDOR_A_ID,
                "status": "placed",
                "fulfilment": "delivery",
                "delivery_fee_ngwee": 500,
                "created_at": "2026-07-09T20:00:00+00:00",
                "cod": False,
                "checkout_group_id": CHECKOUT_LATE_ID,
            },
        ]
    )
    # PAY-01: fulfilment actions require successful prepaid payment.
    fake.tables["payments"].rows.extend(
        [
            {
                "id": str(uuid4()),
                "checkout_group_id": CHECKOUT_PLACED_ID,
                "status": "success",
            },
            {
                "id": str(uuid4()),
                "checkout_group_id": CHECKOUT_CONFIRMED_ID,
                "status": "success",
            },
            {
                "id": str(uuid4()),
                "checkout_group_id": CHECKOUT_LATE_ID,
                "status": "success",
            },
        ]
    )
    fake.tables["order_items"].rows.extend(
        [
            {
                "order_id": ORDER_PLACED_ID,
                "qty": 2,
                "unit_price_ngwee": 5_000,
                "title_snapshot": "Phone case",
            },
            {
                "order_id": ORDER_CONFIRMED_ID,
                "qty": 1,
                "unit_price_ngwee": 12_000,
                "title_snapshot": "Wireless earbuds",
            },
            {
                "order_id": ORDER_LATE_ID,
                "qty": 1,
                "unit_price_ngwee": 8_000,
                "title_snapshot": "Charger",
            },
        ]
    )
    fake.tables["order_events"].rows.append(
        {
            "order_id": ORDER_CONFIRMED_ID,
            "to_status": "confirmed",
            # Seed the confirmation inside "today" so takings (current Lusaka day,
            # computed against the endpoint's real now()) counts it regardless of
            # the calendar date the suite runs on. A fixed date here time-bombs.
            "created_at": datetime.now(UTC).isoformat(),
        }
    )


def _build_queue_app(
    monkeypatch: pytest.MonkeyPatch,
    *,
    archetype: str | None = None,
    business_archetype: str | None = None,
) -> Any:
    fake = FakeSupabaseClient()
    _seed_vendor(fake, archetype=archetype, business_archetype=business_archetype)
    _seed_orders(fake)

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")

    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": USER_A_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: frozenset({"vendor"}),
    )

    service_wrapper = MagicMock()
    service_wrapper.client = fake

    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper
    return app


@pytest.fixture
def queue_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    app = _build_queue_app(monkeypatch)
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def queue_client_electronics(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    app = _build_queue_app(
        monkeypatch,
        archetype="electronics",
        business_archetype="registered_retailer",
    )
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN_A}"}


def test_lusaka_day_bounds_counts_late_evening_as_today() -> None:
    lusaka = ZoneInfo("Africa/Lusaka")
    # 2026-07-10 23:30 Lusaka = 2026-07-10 21:30 UTC
    now = datetime(2026, 7, 10, 21, 30, tzinfo=UTC)
    start, end = lusaka_day_bounds(now=now)
    event_at = datetime(2026, 7, 10, 21, 30, tzinfo=UTC)
    assert start <= event_at < end
    assert start.astimezone(lusaka).date().isoformat() == "2026-07-10"


def test_compute_takings_only_counts_confirmed_in_lusaka_day() -> None:
    day_start, day_end = lusaka_day_bounds(
        now=datetime(2026, 7, 10, 12, 0, tzinfo=UTC),
    )
    total = compute_takings_ngwee(
        confirmed_events=[
            {
                "order_id": ORDER_CONFIRMED_ID,
                "created_at": "2026-07-10T21:30:00+00:00",
            },
            {
                "order_id": ORDER_PLACED_ID,
                "created_at": "2026-07-10T22:00:00+00:00",
            },
        ],
        order_totals={
            ORDER_CONFIRMED_ID: 12_000,
            ORDER_PLACED_ID: 11_000,
        },
        day_start_utc=day_start,
        day_end_utc=day_end,
    )
    assert total == 12_000


def test_needs_action_sort_placed_before_confirmed_and_sla_first() -> None:
    now = datetime(2026, 7, 10, 12, 0, tzinfo=UTC)
    placed_recent = OrderQueueItem(
        id="recent-placed",
        status="placed",
        fulfilment="delivery",
        total_ngwee=1_000,
        item_count=1,
        preview_title="A",
        created_at="2026-07-10T11:30:00+00:00",
        available_actions=["confirm", "reject"],
        urgency=compute_urgency(
            status="placed",
            created_at=datetime(2026, 7, 10, 11, 30, tzinfo=UTC),
            now=now,
        ),
    )
    placed_overdue = OrderQueueItem(
        id="overdue-placed",
        status="placed",
        fulfilment="delivery",
        total_ngwee=2_000,
        item_count=1,
        preview_title="B",
        created_at="2026-07-10T06:00:00+00:00",
        available_actions=["confirm", "reject"],
        urgency=compute_urgency(
            status="placed",
            created_at=datetime(2026, 7, 10, 6, 0, tzinfo=UTC),
            now=now,
        ),
    )
    confirmed = OrderQueueItem(
        id="confirmed",
        status="confirmed",
        fulfilment="pickup",
        total_ngwee=3_000,
        item_count=1,
        preview_title="C",
        created_at="2026-07-10T05:00:00+00:00",
        available_actions=["pack"],
        urgency=compute_urgency(
            status="confirmed",
            created_at=datetime(2026, 7, 10, 5, 0, tzinfo=UTC),
            now=now,
        ),
    )

    ordered = sort_needs_action([confirmed, placed_recent, placed_overdue])
    assert [item.id for item in ordered] == [
        "overdue-placed",
        "recent-placed",
        "confirmed",
    ]


def test_dashboard_takings_and_needs_action(queue_client: TestClient) -> None:
    response = queue_client.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["takings_ngwee"] == 12_000
    assert body["needs_action"][0]["status"] == "placed"
    assert body["needs_action"][0]["id"] == ORDER_LATE_ID
    # Legacy vendor with no archetype on file → null, drives the default UX.
    assert body["archetype"] is None


def test_dashboard_returns_persisted_archetype(
    queue_client_electronics: TestClient,
) -> None:
    response = queue_client_electronics.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    assert response.json()["archetype"] == "electronics"
    assert response.json()["business_archetype"] == "registered_retailer"


def test_queue_filter_status(queue_client: TestClient) -> None:
    response = queue_client.get(
        "/vendor/orders/queue",
        params={"status": "confirmed"},
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == ORDER_CONFIRMED_ID
    assert body[0]["available_actions"] == ["reject", "pack"]


def _fake_of(app: Any) -> FakeSupabaseClient:
    wrapper = app.dependency_overrides[get_supabase_client]()
    fake = wrapper.client
    assert isinstance(fake, FakeSupabaseClient)
    return fake


def test_dashboard_only_loads_items_for_cards_shown_and_orders_confirmed_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_queue_app(monkeypatch)
    fake = _fake_of(app)
    # 30 more placed orders: only 10 cards are shown, so items are not read for the rest.
    for index in range(30):
        order_id = f"00000000-0000-0000-0000-{index:012d}"
        fake.tables["orders"].rows.append(
            {
                "id": order_id,
                "vendor_id": VENDOR_A_ID,
                "status": "placed",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 0,
                "created_at": f"2026-07-08T10:{index:02d}:00+00:00",
                "cod": True,
                "checkout_group_id": None,
            }
        )
    with TestClient(app) as client:
        response = client.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert len(body["needs_action"]) == 10
    assert body["queue_counts"]["all"] == 33
    assert body["queue_counts"]["needs_action"] == 33
    # 10 cards shown + the 1 order confirmed today, deduplicated: never all 33 orders.
    assert max(fake.tables["order_items"].in_calls) <= 11
    assert body["takings_ngwee"] == 12_000


def test_dashboard_confirm_events_are_limited_to_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_queue_app(monkeypatch)
    fake = _fake_of(app)
    # An older confirmation of the same order must not be read or counted twice.
    fake.tables["order_events"].rows.append(
        {
            "order_id": ORDER_PLACED_ID,
            "to_status": "confirmed",
            "created_at": "2026-01-01T10:00:00+00:00",
        }
    )
    with TestClient(app) as client:
        response = client.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    assert response.json()["takings_ngwee"] == 12_000


def test_dashboard_skips_payment_lookup_for_orders_it_cannot_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_queue_app(monkeypatch)
    fake = _fake_of(app)
    for index in range(150):
        fake.tables["orders"].rows.append(
            {
                "id": f"11111111-0000-0000-0000-{index:012d}",
                "vendor_id": VENDOR_A_ID,
                "status": "completed",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 0,
                "created_at": "2026-05-01T10:00:00+00:00",
                "cod": False,
                "checkout_group_id": f"22222222-0000-0000-0000-{index:012d}",
            }
        )
    with TestClient(app) as client:
        response = client.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    body = response.json()
    # Only the three live prepaid orders need a payments lookup, not the 150 completed ones.
    assert fake.tables["payments"].in_calls == [3]
    # Completed orders are still counted, but they are not waiting on the seller.
    assert body["queue_counts"]["all"] == 153
    assert all(item["status"] != "completed" for item in body["needs_action"])


def test_queue_chunks_large_in_lists_and_keeps_every_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _build_queue_app(monkeypatch)
    fake = _fake_of(app)
    for index in range(250):
        order_id = f"33333333-0000-0000-0000-{index:012d}"
        fake.tables["orders"].rows.append(
            {
                "id": order_id,
                "vendor_id": VENDOR_A_ID,
                "status": "delivered",
                "fulfilment": "pickup",
                "delivery_fee_ngwee": 0,
                "created_at": "2026-04-01T10:00:00+00:00",
                "cod": True,
                "checkout_group_id": None,
            }
        )
        fake.tables["order_items"].rows.append(
            {
                "order_id": order_id,
                "qty": 1,
                "unit_price_ngwee": 100,
                "title_snapshot": f"Item {index}",
            }
        )
    with TestClient(app) as client:
        response = client.get(
            "/vendor/orders/queue", params={"status": "all"}, headers=_auth_headers()
        )
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 253
    assert all(item["item_count"] == 1 for item in body)
    # 253 ids -> 3 chunks, none over 100 ids (URL length stays bounded).
    assert sorted(fake.tables["order_items"].in_calls) == [53, 100, 100]
    assert max(fake.tables["order_items"].in_calls) <= 100


def _add_order(
    fake: FakeSupabaseClient,
    *,
    order_id: str,
    status: str,
    cod: bool,
    events: list[str],
    checkout_group_id: str | None = None,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": order_id,
            "vendor_id": VENDOR_A_ID,
            "status": status,
            "fulfilment": "delivery",
            "delivery_fee_ngwee": 3_000,
            "created_at": "2026-07-10T09:00:00+00:00",
            "cod": cod,
            "checkout_group_id": checkout_group_id,
        }
    )
    fake.tables["order_items"].rows.append(
        {
            "order_id": order_id,
            "qty": 1,
            "unit_price_ngwee": 15_000,
            "title_snapshot": "Dress",
        }
    )
    for to_status in events:
        fake.tables["order_events"].rows.append(
            {
                "order_id": order_id,
                "to_status": to_status,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )


def _takings_with(monkeypatch: pytest.MonkeyPatch, **order: Any) -> int:
    app = _build_queue_app(monkeypatch)
    _add_order(_fake_of(app), **order)
    with TestClient(app) as client:
        response = client.get("/vendor/orders/dashboard", headers=_auth_headers())
    assert response.status_code == 200
    return int(response.json()["takings_ngwee"])


CASH_ORDER_ID = "99999999-9999-9999-9999-999999999991"


def test_customers_paid_ignores_cash_order_until_cash_is_collected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A confirmed K180 cash order is not paid yet: only the seeded K120 prepaid order counts."""
    takings = _takings_with(
        monkeypatch, order_id=CASH_ORDER_ID, status="shipped", cod=True, events=["confirmed"]
    )
    assert takings == 12_000


def test_customers_paid_counts_cash_order_once_delivery_is_recorded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    takings = _takings_with(
        monkeypatch,
        order_id=CASH_ORDER_ID,
        status="completed",
        cod=True,
        events=["confirmed", "delivered"],
    )
    assert takings == 12_000 + 18_000


def test_customers_paid_ignores_cancelled_order_confirmed_earlier_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The K360 bug: a cancelled cash order confirmed this morning was still summed."""
    takings = _takings_with(
        monkeypatch,
        order_id=CASH_ORDER_ID,
        status="cancelled",
        cod=True,
        events=["confirmed", "cancelled"],
    )
    assert takings == 12_000


@pytest.mark.parametrize("status", ["confirmed", "processing", "ready", "shipped", "completed"])
def test_customers_paid_keeps_counting_a_paid_prepaid_order_as_it_moves_on(
    monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    """Accept, pack and ship in one sitting must not drop the order from today's total."""
    takings = _takings_with(
        monkeypatch,
        order_id=CASH_ORDER_ID,
        status=status,
        cod=False,
        events=["confirmed"],
        checkout_group_id=CHECKOUT_CONFIRMED_ID,
    )
    assert takings == 12_000 + 18_000
