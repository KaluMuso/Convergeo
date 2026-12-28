from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from app.deps import get_supabase_client
from app.errors import AppError
from app.main import create_app
from app.routers.admin_orders import DispatchRequest, _build_dispatch_note
from app.routers.vendor_orders import (
    ACTION_EVENT_MAP,
    _assert_vendor_owns_order,
    _available_vendor_actions,
    _load_vendor_for_owner,
)
from app.services.branches.context import reset_acting_branch_id, set_acting_branch_id
from app.services.orders.state import (
    AUTO_CONFIRM_NOTE,
    SYSTEM_ACTOR_ID,
    ActorRole,
    OrderEvent,
    OrderStatus,
    TransitionOutcome,
)
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError

USER_A_ID = "11111111-1111-1111-1111-111111111111"
USER_B_ID = "22222222-2222-2222-2222-222222222222"
VENDOR_A_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
VENDOR_B_ID = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
VENDOR_A2_ID = "a2a2a2a2-a2a2-a2a2-a2a2-a2a2a2a2a2a2"
ORDER_A2_ID = "d2d2d2d2-d2d2-d2d2-d2d2-d2d2d2d2d2d2"
CUSTOMER_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_B_ID = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
CHECKOUT_GROUP_ID = "ffffffff-ffff-ffff-ffff-ffffffffffff"
TOKEN_A = "vendor-a-token"
TOKEN_B = "vendor-b-token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | list[dict[str, Any]] | None = None
        self._order: tuple[str, bool] | None = None
        self._limit: int | None = None

    def select(self, columns: str, *, count: str | None = None) -> FakeQuery:
        _ = count
        return self

    def eq(self, column: str, value: Any) -> FakeQuery:
        self._filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> FakeQuery:
        self._filters.append(("in", column, list(values)))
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

    def execute(self) -> MagicMock:
        if self._pending_op == "insert":
            assert isinstance(self._payload, dict)
            row = dict(self._payload)
            if "id" not in row:
                row["id"] = str(uuid4())
            self._parent.rows.append(row)
            return MagicMock(data=[row], count=None)

        rows = self._filtered_rows()
        if self._order is not None:
            column, desc = self._order
            rows = sorted(rows, key=lambda row: row.get(column, ""), reverse=desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._maybe_single:
            if len(rows) > 1:
                # PostgREST answers 406 ("more than one row") for .maybe_single().
                raise RuntimeError("PGRST116: JSON object requested, multiple rows returned")
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))

    def _filtered_rows(self) -> list[dict[str, Any]]:
        rows = list(self._parent.rows)
        for op, column, value in self._filters:
            if op == "eq":
                rows = [row for row in rows if row.get(column) == value]
            elif op == "in":
                rows = [row for row in rows if row.get(column) in value]
        return rows


class FakeTable:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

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
            "profiles": FakeTable(),
            "checkout_groups": FakeTable(),
            "notification_outbox": FakeTable(),
        }

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


def _seed_vendors(fake: FakeSupabaseClient) -> None:
    fake.tables["vendors"].rows.extend(
        [
            {
                "id": VENDOR_A_ID,
                "owner_user_id": USER_A_ID,
                "status": "active",
            },
            {
                "id": VENDOR_B_ID,
                "owner_user_id": USER_B_ID,
                "status": "active",
            },
        ]
    )


def _seed_order(
    fake: FakeSupabaseClient,
    *,
    order_id: str,
    vendor_id: str,
    status: str = "placed",
    fulfilment: str = "delivery",
    cod: bool = False,
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": order_id,
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "vendor_id": vendor_id,
            "customer_id": CUSTOMER_ID,
            "status": status,
            "fulfilment": fulfilment,
            "cod": cod,
            "delivery_fee_ngwee": 0,
            "created_at": "2026-07-10T00:00:00Z",
        }
    )


def _seed_payment(fake: FakeSupabaseClient, *, status: str = "success") -> None:
    fake.tables["payments"].rows.append(
        {
            "id": str(uuid4()),
            "checkout_group_id": CHECKOUT_GROUP_ID,
            "status": status,
        }
    )


def _mock_auth(monkeypatch: pytest.MonkeyPatch, user_id: str) -> None:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles",
        lambda uid, service_client: frozenset({"vendor"}),
    )


def _mock_supabase(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient) -> MagicMock:
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: service_wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: service_wrapper)
    return service_wrapper


def _apply_supabase_overrides(app: Any, service_wrapper: MagicMock) -> None:
    app.dependency_overrides[get_supabase_client] = lambda: service_wrapper


def _transition_outcome(
    *,
    order_id: str,
    from_status: str,
    to_status: str,
    event: OrderEvent,
) -> TransitionOutcome:
    return TransitionOutcome(
        order_id=order_id,
        from_status=OrderStatus(from_status),
        to_status=OrderStatus(to_status),
        event=event,
        actor_id=USER_A_ID,
        note="test",
    )


@pytest.fixture
def fake_client() -> FakeSupabaseClient:
    return FakeSupabaseClient()


@pytest.fixture
def orders_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> Generator[TestClient, None, None]:
    _mock_auth(monkeypatch, USER_A_ID)
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, status="placed")
    _seed_payment(fake_client, status="success")
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()


def _auth_headers(token: str = TOKEN_A) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_assert_vendor_owns_order_rejects_cross_vendor() -> None:
    with pytest.raises(AppError) as exc_info:
        _assert_vendor_owns_order(
            vendor_id=VENDOR_B_ID,
            order_row={"vendor_id": VENDOR_A_ID},
        )
    assert exc_info.value.http_status == 403


def test_available_actions_placed_includes_confirm_and_reject() -> None:
    actions = _available_vendor_actions(status="placed", fulfilment="delivery")
    assert "confirm" in actions
    assert "reject" in actions
    assert "ship" not in actions


def test_available_actions_processing_delivery_includes_ship_and_ready_for_collection() -> None:
    actions = _available_vendor_actions(status="processing", fulfilment="delivery")
    assert actions == ["ship", "ready_for_collection"]


def test_ready_delivery_order_waits_for_courier_not_counter_handover() -> None:
    # Logistics phase 1: a delivery order marked ready is collected by the rider;
    # it can never be "picked up" at the counter, and courier dispatch hides ship.
    assert _available_vendor_actions(status="ready", fulfilment="delivery") == ["ship"]
    assert (
        _available_vendor_actions(status="ready", fulfilment="delivery", courier_dispatch=True)
        == []
    )
    assert _available_vendor_actions(status="processing", fulfilment="pickup") == [
        "ready_for_pickup"
    ]


def test_available_actions_processing_pickup_includes_ready_for_pickup() -> None:
    actions = _available_vendor_actions(status="processing", fulfilment="pickup")
    assert actions == ["ready_for_pickup"]


def test_get_order_returns_available_actions(orders_client: TestClient) -> None:
    response = orders_client.get(f"/vendor/orders/{ORDER_A_ID}", headers=_auth_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "placed"
    assert payload["paid"] is True
    assert "confirm" in payload["available_actions"]
    assert "reject" in payload["available_actions"]


STAFF_ID = "99999999-9999-9999-9999-999999999999"


def _seed_event(
    fake: FakeSupabaseClient, *, actor: str | None, to_status: str, note: str, minute: int
) -> None:
    fake.tables["order_events"].rows.append(
        {
            "id": str(uuid4()),
            "order_id": ORDER_A_ID,
            "actor": actor,
            "from_status": "placed",
            "to_status": to_status,
            "note": note,
            "created_at": f"2026-12-01T10:{minute:02d}:00+00:00",
        }
    )


def _timeline(client: TestClient) -> list[dict[str, Any]]:
    response = client.get(f"/vendor/orders/{ORDER_A_ID}", headers=_auth_headers())
    assert response.status_code == 200, response.text
    return list(response.json()["timeline"])


@pytest.mark.parametrize("actor", [STAFF_ID, None])
def test_timeline_hides_notes_and_ids_of_anyone_not_on_the_order(
    orders_client: TestClient, fake_client: FakeSupabaseClient, actor: str | None
) -> None:
    _seed_event(fake_client, actor=actor, to_status="cancelled", note="Staff-only remark", minute=1)
    event = _timeline(orders_client)[0]
    assert event["to_status"] == "cancelled"
    assert event["note"] is None
    assert event["actor"] is None


def test_timeline_keeps_the_courier_note_written_by_staff(
    orders_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    note = _build_dispatch_note(
        DispatchRequest(courier="yango", tracking_note="Bay 4", event=OrderEvent.SHIP)
    )
    _seed_event(fake_client, actor=STAFF_ID, to_status="shipped", note=note, minute=1)
    event = _timeline(orders_client)[0]
    assert event["note"] == note
    assert event["actor"] is None


def test_timeline_shows_participant_and_automatic_notes(
    orders_client: TestClient, fake_client: FakeSupabaseClient
) -> None:
    actors = [USER_A_ID, CUSTOMER_ID, SYSTEM_ACTOR_ID]
    for minute, actor in enumerate(actors):
        _seed_event(
            fake_client, actor=actor, to_status="confirmed", note=f"n{minute}", minute=minute
        )
    timeline = _timeline(orders_client)
    assert [event["note"] for event in timeline] == ["n0", "n1", "n2"]
    assert [event["actor"] for event in timeline] == actors


@pytest.mark.parametrize(
    ("note", "shown"), [(AUTO_CONFIRM_NOTE, AUTO_CONFIRM_NOTE), ("Typed by a person", None)]
)
def test_timeline_shows_only_the_automatic_completion_note(
    orders_client: TestClient, fake_client: FakeSupabaseClient, note: str, shown: str | None
) -> None:
    _seed_event(fake_client, actor=SYSTEM_ACTOR_ID, to_status="completed", note=note, minute=1)
    event = _timeline(orders_client)[0]
    assert event["note"] == shown
    assert event["actor"] == SYSTEM_ACTOR_ID


def test_unpaid_prepaid_order_hides_fulfilment_actions(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_auth(monkeypatch, USER_A_ID)
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, status="placed")
    # No successful payment seeded.
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(f"/vendor/orders/{ORDER_A_ID}", headers=_auth_headers())
        assert response.status_code == 200
        payload = response.json()
        assert payload["paid"] is False
        assert payload["available_actions"] == ["reject"]
    app.dependency_overrides.clear()


def _get_order_as(
    monkeypatch: pytest.MonkeyPatch, fake: FakeSupabaseClient, user_id: str, token: str
) -> Any:
    _mock_auth(monkeypatch, user_id)
    service_wrapper = _mock_supabase(monkeypatch, fake)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get(f"/vendor/orders/{ORDER_A_ID}", headers=_auth_headers(token))
    app.dependency_overrides.clear()
    return response


def test_cod_order_shows_checkout_phone_to_its_own_shop(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, cod=True)
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260971234567"}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_A_ID, TOKEN_A)
    assert response.status_code == 200
    assert response.json()["customer_phone"] == "+260971234567"


def test_cod_order_prefers_the_checkout_phone_over_the_profile_phone(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, cod=True)
    fake_client.tables["profiles"].rows.append({"id": CUSTOMER_ID, "phone": "+260961111111"})
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260971234567"}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_A_ID, TOKEN_A)
    assert response.json()["customer_phone"] == "+260971234567"


def test_cod_order_falls_back_to_the_profile_phone(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, cod=True)
    fake_client.tables["profiles"].rows.append({"id": CUSTOMER_ID, "phone": "+260961111111"})
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": None}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_A_ID, TOKEN_A)
    assert response.json()["customer_phone"] == "+260961111111"


def test_prepaid_order_never_exposes_a_phone(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, cod=False)
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260971234567"}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_A_ID, TOKEN_A)
    assert response.status_code == 200
    assert response.json()["customer_phone"] is None


@pytest.mark.parametrize("status", ["completed", "cancelled"])
def test_finished_cod_order_no_longer_shows_the_phone(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient, status: str
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, status=status, cod=True)
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260971234567"}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_A_ID, TOKEN_A)
    assert response.status_code == 200
    assert response.json()["customer_phone"] is None


def test_other_shop_cannot_read_a_cod_orders_phone(
    monkeypatch: pytest.MonkeyPatch, fake_client: FakeSupabaseClient
) -> None:
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, cod=True)
    fake_client.tables["checkout_groups"].rows.append(
        {"id": CHECKOUT_GROUP_ID, "contact_phone": "+260971234567"}
    )
    response = _get_order_as(monkeypatch, fake_client, USER_B_ID, TOKEN_B)
    assert response.status_code == 403
    assert "260971234567" not in response.text


def test_vendor_b_cannot_act_on_vendor_a_order(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    _mock_auth(monkeypatch, USER_B_ID)
    _seed_vendors(fake_client)
    _seed_order(fake_client, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, status="placed")
    service_wrapper = _mock_supabase(monkeypatch, fake_client)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/vendor/orders/{ORDER_A_ID}/confirm",
            headers=_auth_headers(TOKEN_B),
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    app.dependency_overrides.clear()


def _two_shop_owner_client(
    monkeypatch: pytest.MonkeyPatch,
    fake: FakeSupabaseClient,
) -> tuple[Any, TestClient]:
    """USER_A owns two active shops; no X-Vendor-Branch header is sent."""
    _mock_auth(monkeypatch, USER_A_ID)
    _seed_vendors(fake)
    fake.tables["vendors"].rows.append(
        {"id": VENDOR_A2_ID, "owner_user_id": USER_A_ID, "status": "active"}
    )
    _seed_order(fake, order_id=ORDER_A_ID, vendor_id=VENDOR_A_ID, status="placed")
    _seed_order(fake, order_id=ORDER_A2_ID, vendor_id=VENDOR_A2_ID, status="placed")
    _seed_payment(fake, status="success")
    service_wrapper = _mock_supabase(monkeypatch, fake)
    app = create_app()
    _apply_supabase_overrides(app, service_wrapper)
    return app, TestClient(app, raise_server_exceptions=False)


def test_two_shop_owner_reads_either_shops_order_without_branch_header(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    with client:
        for order_id in (ORDER_A_ID, ORDER_A2_ID):
            response = client.get(f"/vendor/orders/{order_id}", headers=_auth_headers())
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "placed"
    app.dependency_overrides.clear()


@patch("app.routers.vendor_orders.transition_order")
def test_two_shop_owner_confirms_the_second_shops_order_without_branch_header(
    mock_transition: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A2_ID,
        from_status="placed",
        to_status="confirmed",
        event=OrderEvent.CONFIRM,
    )
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    with client:
        response = client.post(f"/vendor/orders/{ORDER_A2_ID}/confirm", headers=_auth_headers())
        assert response.status_code == 200, response.text
    mock_transition.assert_called_once()
    app.dependency_overrides.clear()


def test_two_shop_owner_cannot_act_on_another_owners_order(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    _seed_order(fake_client, order_id=ORDER_B_ID, vendor_id=VENDOR_B_ID, status="placed")
    with client:
        for method, path in (("get", ""), ("post", "/confirm")):
            response = getattr(client, method)(
                f"/vendor/orders/{ORDER_B_ID}{path}", headers=_auth_headers()
            )
            assert response.status_code == 403, response.text
            assert response.json()["error"]["code"] == "forbidden"
    app.dependency_overrides.clear()


def test_two_shop_owner_list_without_branch_header_gets_a_clear_400(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    with client:
        response = client.get("/vendor/orders/queue", headers=_auth_headers())
        assert response.status_code == 400, response.text
        assert response.json()["error"]["code"] == "validation_error"
        assert response.json()["error"]["details"]["message_key"] == "vendor.errors.branch_required"
    app.dependency_overrides.clear()


def test_branch_header_picks_the_named_shop_for_a_two_shop_owner() -> None:
    # The queue endpoint also needs the database pool, so check the lookup it calls directly.
    fake = FakeSupabaseClient()
    fake.tables["vendors"].rows.extend(
        [
            {"id": VENDOR_A_ID, "owner_user_id": USER_A_ID, "status": "active"},
            {"id": VENDOR_A2_ID, "owner_user_id": USER_A_ID, "status": "active"},
        ]
    )
    service_wrapper = MagicMock()
    service_wrapper.client = fake
    token = set_acting_branch_id(VENDOR_A2_ID)
    try:
        vendor = _load_vendor_for_owner(service_wrapper, USER_A_ID)
    finally:
        reset_acting_branch_id(token)
    assert vendor["id"] == VENDOR_A2_ID


def test_branch_header_naming_a_shop_the_user_does_not_own_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    with client:
        # VENDOR_B belongs to USER_B: the header cannot widen what USER_A may act on.
        response = client.get(
            f"/vendor/orders/{ORDER_A_ID}",
            headers={**_auth_headers(), "X-Vendor-Branch": VENDOR_B_ID},
        )
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "forbidden"
    app.dependency_overrides.clear()


def test_branch_header_for_the_other_own_shop_cannot_act_on_this_shops_order(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    with client:
        # Acting as shop A2 on shop A's order stays refused, as before.
        response = client.get(
            f"/vendor/orders/{ORDER_A_ID}",
            headers={**_auth_headers(), "X-Vendor-Branch": VENDOR_A2_ID},
        )
        assert response.status_code == 403, response.text
    app.dependency_overrides.clear()


def test_vendor_role_user_without_a_shop_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    fake_client: FakeSupabaseClient,
) -> None:
    app, client = _two_shop_owner_client(monkeypatch, fake_client)
    _mock_auth(monkeypatch, "33333333-3333-3333-3333-333333333333")
    with client:
        for method, path in (
            ("get", f"/vendor/orders/{ORDER_A_ID}"),
            ("get", "/vendor/orders/queue"),
        ):
            response = getattr(client, method)(path, headers=_auth_headers())
            assert response.status_code == 403, response.text
            assert response.json()["error"]["code"] == "forbidden"
    app.dependency_overrides.clear()


@patch("app.routers.vendor_orders.transition_order")
def test_confirm_emits_outbox(
    mock_transition: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID,
        from_status="placed",
        to_status="confirmed",
        event=OrderEvent.CONFIRM,
    )

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/confirm",
        headers=_auth_headers(),
    )
    assert response.status_code == 200
    mock_transition.assert_called_once()
    call_kwargs = mock_transition.call_args.kwargs
    assert call_kwargs["event"] == OrderEvent.CONFIRM
    assert call_kwargs["actor_role"] == ActorRole.VENDOR
    assert call_kwargs["actor_id"] == USER_A_ID

    outbox = fake_client.tables["notification_outbox"].rows
    assert len(outbox) == 1
    # Dedupe key is qualified by the destination status so every transition of an
    # order enqueues its own notification (not just the first).
    assert outbox[0]["dedupe_key"] == f"order-status-changed:{ORDER_A_ID}:confirmed:whatsapp"
    assert outbox[0]["template"] == "order_status_changed"


@patch("app.routers.vendor_orders.transition_order")
def test_illegal_action_from_state_rejected(
    mock_transition: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["status"] = "shipped"

    from app.services.orders.state import OrderTransitionError

    mock_transition.side_effect = OrderTransitionError(
        "No transition for shipped + confirm",
        from_status="shipped",
        event="confirm",
        actor_role="vendor",
    )

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/confirm",
        headers=_auth_headers(),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "order_invalid_transition"


def test_reject_requires_reason(orders_client: TestClient) -> None:
    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/reject",
        headers=_auth_headers(),
        json={"reason": ""},
    )
    assert response.status_code == 422


def test_ship_requires_tracking_note(
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["status"] = "processing"

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/ship",
        headers=_auth_headers(),
        json={"tracking_note": ""},
    )
    assert response.status_code == 422


@patch("app.routers.vendor_orders.resolve_operator_refund_destination")
@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_on_paid_order_enqueues_refund_event(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    mock_dest: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    _seed_payment(fake_client, status="success")
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID,
        from_status="placed",
        to_status="cancelled",
        event=OrderEvent.REJECT,
    )

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/reject",
        headers=_auth_headers(),
        json={"reason": "Out of stock"},
    )
    assert response.status_code == 200
    mock_transition.assert_called_once()
    assert mock_transition.call_args.kwargs["refund_path"] is True

    outbox = fake_client.tables["notification_outbox"].rows
    assert len(outbox) == 2
    dedupe_keys = {row["dedupe_key"] for row in outbox}
    assert f"order-status-changed:{ORDER_A_ID}:cancelled:whatsapp" in dedupe_keys
    assert f"order-refund-required:{ORDER_A_ID}:whatsapp" in dedupe_keys
    refund_rows = [row for row in outbox if row["template"] == "order_refund_required"]
    assert refund_rows[0]["payload"]["reason"] == "Out of stock"


def _reject_paid(orders_client: TestClient, fake_client: FakeSupabaseClient) -> Any:
    _seed_payment(fake_client, status="success")
    return orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/reject",
        headers=_auth_headers(),
        json={"reason": "Out of stock"},
    )


@patch("app.routers.vendor_orders.resolve_operator_refund_destination")
@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_paid_order_creates_refund_to_paying_number_only(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    mock_dest: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID, from_status="placed", to_status="cancelled", event=OrderEvent.REJECT
    )
    mock_dest.return_value = ("260971234567", "mtn")

    assert _reject_paid(orders_client, fake_client).status_code == 200

    # Destination resolved from the paying number: the vendor can name no number.
    assert mock_dest.call_args.kwargs["requested_momo"] is None
    mock_refund.assert_called_once()
    kwargs = mock_refund.call_args.kwargs
    assert kwargs["order_id"] == ORDER_A_ID
    assert kwargs["lane"] == 1
    assert kwargs["customer_momo"] == "260971234567"
    assert kwargs["customer_rail"] == "mtn"
    assert kwargs["idempotency_key"] == f"vendor-reject-{ORDER_A_ID}"


@pytest.mark.parametrize("broken", ["_enqueue_status_notification", "_enqueue_refund_notification"])
@patch("app.routers.vendor_orders.resolve_operator_refund_destination")
@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_paid_order_starts_the_refund_when_a_notice_cannot_be_queued(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    mock_dest: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    caplog: pytest.LogCaptureFixture,
    broken: str,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID, from_status="placed", to_status="cancelled", event=OrderEvent.REJECT
    )
    mock_dest.return_value = ("260971234567", "mtn")

    error = APIError({"code": "57014", "message": "timeout for a buyer row"})
    with (
        patch(f"app.routers.vendor_orders.{broken}", side_effect=error),
        caplog.at_level("ERROR"),
    ):
        response = _reject_paid(orders_client, fake_client)

    # The cancel is saved and cannot be repeated, so the shop must not see an error and the
    # buyer's money must be on its way back.
    assert response.status_code == 200
    assert response.json()["to_status"] == "cancelled"
    mock_refund.assert_called_once()
    alerts = [r for r in caplog.records if getattr(r, "alert", None)]
    assert [r.alert for r in alerts] == ["vendor_order_notice_not_queued"]  # type: ignore[attr-defined]
    assert "buyer row" not in caplog.text
    # The other message still goes out.
    templates = [row["template"] for row in fake_client.tables["notification_outbox"].rows]
    assert len(templates) == 1


@patch("app.routers.vendor_orders.alert_refund_owed")
@patch("app.routers.vendor_orders.resolve_operator_refund_destination")
@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_paid_order_refund_failure_keeps_reject_and_alerts(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    mock_dest: MagicMock,
    mock_owed: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID, from_status="placed", to_status="cancelled", event=OrderEvent.REJECT
    )
    mock_dest.return_value = ("260971234567", "mtn")
    mock_refund.side_effect = AppError(code="refund_unavailable", message="off", http_status=409)

    with caplog.at_level("ERROR"):
        response = _reject_paid(orders_client, fake_client)

    assert response.status_code == 200
    assert response.json()["to_status"] == "cancelled"
    assert any(getattr(r, "alert", None) == "vendor_reject_refund_pending" for r in caplog.records)
    mock_owed.assert_called_once()
    assert mock_owed.call_args.kwargs["order_id"] == ORDER_A_ID


@patch("app.routers.vendor_orders.resolve_operator_refund_destination")
@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_paid_order_without_verified_number_creates_no_refund(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    mock_dest: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID, from_status="placed", to_status="cancelled", event=OrderEvent.REJECT
    )
    mock_dest.side_effect = AppError(
        code="refund.destination_unverified", message="x", http_status=422
    )

    assert _reject_paid(orders_client, fake_client).status_code == 200
    mock_refund.assert_not_called()


@patch("app.routers.vendor_orders.execute_refund")
@patch("app.routers.vendor_orders.transition_order")
def test_reject_unpaid_order_creates_no_refund(
    mock_transition: MagicMock,
    mock_refund: MagicMock,
    orders_client: TestClient,
) -> None:
    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID, from_status="placed", to_status="cancelled", event=OrderEvent.REJECT
    )
    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/reject",
        headers=_auth_headers(),
        json={"reason": "Out of stock"},
    )
    assert response.status_code == 200
    mock_refund.assert_not_called()


@patch("app.routers.vendor_orders.transition_order")
def test_ship_passes_tracking_note_to_transition(
    mock_transition: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["status"] = "processing"

    mock_transition.return_value = _transition_outcome(
        order_id=ORDER_A_ID,
        from_status="processing",
        to_status="shipped",
        event=OrderEvent.SHIP,
    )

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/ship",
        headers=_auth_headers(),
        json={"tracking_note": "Yango driver John 0977123456"},
    )
    assert response.status_code == 200
    assert mock_transition.call_args.kwargs["note"] == "Yango driver John 0977123456"


@pytest.mark.parametrize(
    ("cod", "confirmed_at", "pending"),
    [(True, None, True), (True, "2026-12-24T08:00:00+00:00", False), (False, None, False)],
)
def test_order_detail_flags_cash_orders_awaiting_phone_confirmation(
    cod: bool,
    confirmed_at: str | None,
    pending: bool,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["cod"] = cod
            row["cod_phone_confirmed_at"] = confirmed_at

    response = orders_client.get(f"/vendor/orders/{ORDER_A_ID}", headers=_auth_headers())

    assert response.status_code == 200, response.text
    assert response.json()["cash_phone_confirm_pending"] is pending


def test_available_actions_hide_ship_when_courier_dispatch_ships() -> None:
    actions = _available_vendor_actions(
        status="processing", fulfilment="delivery", courier_dispatch=True
    )
    assert "ship" not in actions


@patch("app.routers.vendor_orders.courier_dispatch_owns_shipping", return_value=True)
@patch("app.routers.vendor_orders.transition_order")
def test_ship_refused_while_courier_dispatch_ships_the_order(
    mock_transition: MagicMock,
    _mock_owns: MagicMock,
    orders_client: TestClient,
    fake_client: FakeSupabaseClient,
) -> None:
    for row in fake_client.tables["orders"].rows:
        if row["id"] == ORDER_A_ID:
            row["status"] = "processing"

    response = orders_client.post(
        f"/vendor/orders/{ORDER_A_ID}/ship",
        headers=_auth_headers(),
        json={"tracking_note": "My cousin's boda boda"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "orders.courier_dispatch_ships"
    mock_transition.assert_not_called()


def test_action_event_map_covers_all_vendor_actions() -> None:
    assert set(ACTION_EVENT_MAP) == {
        "confirm",
        "reject",
        "pack",
        "ship",
        "ready_for_pickup",
        "ready_for_collection",
    }
