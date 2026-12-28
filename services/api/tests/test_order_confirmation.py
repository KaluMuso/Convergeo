from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.services.db import SqlResult
from app.services.orders.state import OrderEvent, OrderStatus, TransitionOutcome
from app.services.orders.support_request_alert import support_request_alert_sql
from fastapi import FastAPI
from fastapi.testclient import TestClient

CUSTOMER_A_ID = "11111111-1111-1111-1111-111111111111"
CUSTOMER_B_ID = "22222222-2222-2222-2222-222222222222"
ORDER_A_ID = "dddddddd-dddd-dddd-dddd-dddddddddddd"
TOKEN_A = "customer-a-token"


class FakeQuery:
    def __init__(self, parent: FakeTable, filters: list[tuple[str, str, Any]]) -> None:
        self._parent = parent
        self._filters = filters
        self._maybe_single = False
        self._pending_op: str | None = None
        self._payload: dict[str, Any] | None = None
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


class _FakeBucket:
    def __init__(self, recorder: dict[str, Any]) -> None:
        self._recorder = recorder

    def create_signed_upload_url(self, path: str) -> dict[str, str]:
        self._recorder["path"] = path
        return {"signed_url": f"https://stack.local/upload/{path}?token=abc", "token": "abc"}


class _FakeStorage:
    def __init__(self, recorder: dict[str, Any]) -> None:
        self._recorder = recorder

    def from_(self, bucket: str) -> _FakeBucket:
        self._recorder["bucket"] = bucket
        return _FakeBucket(self._recorder)


class FakeSupabaseClient:
    def __init__(self, recorder: dict[str, Any] | None = None) -> None:
        self.tables: dict[str, FakeTable] = {
            "orders": FakeTable(),
            "order_events": FakeTable(),
            "disputes": FakeTable(),
            "audit_log": FakeTable(),
            "notification_outbox": FakeTable(),
            "order_items": FakeTable(),
            "returns": FakeTable(),
            "order_item_products": FakeTable(),
        }
        self._storage_recorder = recorder if recorder is not None else {}
        self.storage = _FakeStorage(self._storage_recorder)

    def table(self, name: str) -> FakeTable:
        return self.tables[name]


class _FakeServiceWrapper:
    def __init__(self, client: FakeSupabaseClient) -> None:
        self.client = client


def _make_client(
    *,
    customer_id: str,
    fake: FakeSupabaseClient,
) -> TestClient:
    app: FastAPI = create_app()

    async def override_current_user() -> CurrentUser:
        return CurrentUser(id=customer_id, roles=frozenset({"customer"}), token=TOKEN_A)

    def override_service_client() -> _FakeServiceWrapper:
        return _FakeServiceWrapper(fake)

    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[get_supabase_client] = override_service_client
    return TestClient(app, raise_server_exceptions=False)


def _seed_order(
    fake: FakeSupabaseClient,
    *,
    order_id: str,
    customer_id: str,
    status: str = "delivered",
) -> None:
    fake.tables["orders"].rows.append(
        {
            "id": order_id,
            "customer_id": customer_id,
            "status": status,
            "fulfilment": "delivery",
            "checkout_group_id": str(uuid4()),
        }
    )


def _seed_delivered_event(
    fake: FakeSupabaseClient,
    *,
    order_id: str,
    delivered_at: datetime,
) -> None:
    fake.tables["order_events"].rows.append(
        {
            "order_id": order_id,
            "to_status": "delivered",
            "created_at": delivered_at.isoformat(),
        }
    )


def _transition_outcome() -> TransitionOutcome:
    return TransitionOutcome(
        order_id=ORDER_A_ID,
        from_status=OrderStatus.DELIVERED,
        to_status=OrderStatus.COMPLETED,
        event=OrderEvent.CONFIRM_RECEIVED,
        actor_id=CUSTOMER_A_ID,
        note="Customer confirmed receipt",
    )


@patch("app.routers.order_confirmation._evaluate_and_release")
@patch("app.routers.order_confirmation.transition_order")
def test_double_confirm_idempotent_single_release(
    mock_transition: MagicMock,
    mock_release: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    mock_transition.return_value = _transition_outcome()
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    first = client.post(f"/orders/{ORDER_A_ID}/confirm-received")
    assert first.status_code == 200, first.text
    assert first.json()["already_confirmed"] is False

    fake.tables["orders"].rows[0]["status"] = "completed"
    second = client.post(f"/orders/{ORDER_A_ID}/confirm-received")
    assert second.status_code == 200, second.text
    assert second.json()["already_confirmed"] is True

    mock_transition.assert_called_once()
    mock_release.assert_called_once()
    # _evaluate_and_release(service_client, order_id) — order_id is the 2nd positional arg.
    assert mock_release.call_args.args[1] == ORDER_A_ID


@patch("app.routers.order_confirmation.transition_order")
def test_confirm_calls_real_release_with_client_and_order_id(
    mock_transition: MagicMock,
) -> None:
    """Regression: confirm-received must call the M08-P08 engine as
    evaluate_and_release(service_client, order_id) — NOT order_id= alone (which
    raises TypeError against the real signature and 500s the endpoint)."""
    import app.services.escrow.release as release_mod

    calls: list[tuple[Any, str]] = []

    # Spy carries the REAL M08-P08 signature; a mis-call would TypeError here.
    def _spy(service_client: Any, order_id: str, *, now: Any = None) -> None:
        calls.append((service_client, order_id))

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    mock_transition.return_value = _transition_outcome()
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch.object(release_mod, "evaluate_and_release", _spy):
        response = client.post(f"/orders/{ORDER_A_ID}/confirm-received")

    assert response.status_code == 200, response.text
    assert len(calls) == 1
    assert calls[0][1] == ORDER_A_ID  # order_id passed positionally as the 2nd arg


def _seed_items(fake: FakeSupabaseClient, *item_ids: str) -> None:
    for item_id in item_ids:
        fake.tables["order_items"].rows.append(
            {"id": item_id, "order_id": ORDER_A_ID, "title_snapshot": f"Item {item_id[:2]}"}
        )


ITEM_1 = "e1111111-1111-1111-1111-111111111111"
ITEM_2 = "e2222222-2222-2222-2222-222222222222"
EVIDENCE = f"orders/{CUSTOMER_A_ID}/{ORDER_A_ID}/photo-1.jpg"


def _faulty_body(**extra: Any) -> dict[str, Any]:
    return {
        "category": "faulty",
        "description": "Screen cracked",
        "evidence_paths": [EVIDENCE],
        **extra,
    }


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
@pytest.mark.parametrize("category", ["faulty", "wrong"])
def test_faulty_or_wrong_within_window_makes_a_real_return(
    _mock_window: MagicMock, category: str
) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch(
        "app.routers.order_confirmation.lane1_service.create_lane1_return",
        return_value={"id": "ret-1"},
    ) as create:
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem",
            json=_faulty_body(category=category),
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route"] == "lane1"
    assert body["return_id"] == "ret-1"
    kwargs = create.call_args.kwargs
    assert kwargs["order_item_id"] == ITEM_1
    assert kwargs["customer_id"] == CUSTOMER_A_ID
    assert kwargs["evidence_paths"] == [EVIDENCE]
    assert fake.tables["notification_outbox"].rows == []


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_with_several_items_the_chosen_one_is_returned(_mock_window: MagicMock) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1, ITEM_2)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch(
        "app.routers.order_confirmation.lane1_service.create_lane1_return",
        return_value={"id": "ret-2"},
    ) as create:
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body(order_item_id=ITEM_2)
        )
    assert response.status_code == 200, response.text
    assert create.call_args.kwargs["order_item_id"] == ITEM_2


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_an_item_from_another_order_is_refused(_mock_window: MagicMock) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch("app.routers.order_confirmation.lane1_service.create_lane1_return") as create:
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem",
            json=_faulty_body(order_item_id="e9999999-9999-9999-9999-999999999999"),
        )
    assert response.status_code == 404
    create.assert_not_called()


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_several_items_and_none_chosen_goes_to_support_not_lost(_mock_window: MagicMock) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1, ITEM_2)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with (
        patch("app.routers.order_confirmation.lane1_service.create_lane1_return") as create,
        patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support,
    ):
        response = client.post(f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body())
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    create.assert_not_called()
    assert support.call_args.kwargs["category_label"] == "Item is faulty"


@patch("app.routers.order_confirmation._within_report_window", return_value=False)
def test_faulty_after_window_routes_guidance(_mock_window: MagicMock) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_delivered_event(
        fake,
        order_id=ORDER_A_ID,
        delivered_at=datetime.now(tz=UTC) - timedelta(hours=49),
    )
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    response = client.post(
        f"/orders/{ORDER_A_ID}/report-problem",
        json={"category": "wrong", "description": "Wrong colour", "evidence_paths": []},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route"] == "guidance"
    assert body["within_window"] is False
    assert body["guidance_key"] == "report.guidance.expired"
    assert fake.tables["notification_outbox"].rows == []


def test_not_delivered_creates_dispute_row() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="shipped")
    evidence_path = f"orders/{CUSTOMER_A_ID}/{ORDER_A_ID}/evidence-1.jpg"
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    response = client.post(
        f"/orders/{ORDER_A_ID}/report-problem",
        json={
            "category": "not_delivered",
            "description": "Never arrived",
            "evidence_paths": [evidence_path],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["route"] == "dispute"
    disputes = fake.tables["disputes"].rows
    assert len(disputes) == 1
    assert disputes[0]["order_id"] == ORDER_A_ID
    assert disputes[0]["opener_user_id"] == CUSTOMER_A_ID
    assert disputes[0]["evidence_paths"] == [evidence_path]
    assert body["dispute_id"] == disputes[0]["id"]
    # The buyer's words are kept with the dispute, so staff can read what happened.
    opening = [row for row in fake.tables["audit_log"].rows if row["entity_type"] == "dispute"]
    assert [row["after"]["note"] for row in opening] == ["Never arrived"]


def test_other_reaches_support_by_email_to_the_support_admins() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch("app.routers.order_confirmation.queue_support_request", return_value=2) as support:
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem",
            json={"category": "other", "description": "Need help", "evidence_paths": []},
        )
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    kwargs = support.call_args.kwargs
    assert kwargs["order_id"] == ORDER_A_ID
    assert kwargs["description"] == "Need help"
    assert kwargs["category_label"] == "Something else"


def test_support_is_told_the_shopper_if_nobody_can_be_emailed() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with patch(
        "app.services.orders.support_request_alert.run_sql_script",
        return_value=SqlResult(ok=True, rows=["0"]),
    ):
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem",
            json={"category": "other", "description": "Need help", "evidence_paths": []},
        )
    assert response.status_code == 503  # an honest error, not a silent drop


def test_support_alert_sql_goes_to_support_admins_only_and_leaves_phone_out() -> None:
    sql = support_request_alert_sql(
        request_id=ORDER_A_ID,
        order_id=ORDER_A_ID,
        order_reference="DDDDDDDD",
        category_label="Something else",
        description='it\'s "broken"; DROP TABLE x;--',
        evidence_count=2,
    )
    assert "support.manage" in sql
    assert "ON CONFLICT (dedupe_key) DO NOTHING" in sql
    assert "''s broken" not in sql and "it''s" in sql  # quotes are escaped
    assert "phone" not in sql and "evidence_paths" not in sql


def test_48h_window_boundary_within() -> None:
    from app.routers.order_confirmation import _within_report_window

    delivered_at = datetime.now(tz=UTC) - timedelta(hours=47, minutes=59)
    assert _within_report_window(delivered_at) is True


def test_48h_window_boundary_after() -> None:
    from app.routers.order_confirmation import _within_report_window

    delivered_at = datetime.now(tz=UTC) - timedelta(hours=48, minutes=1)
    assert _within_report_window(delivered_at) is False


def test_evidence_sign_owner_scoped() -> None:
    recorder: dict[str, Any] = {}
    fake = FakeSupabaseClient(recorder)
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    response = client.post(
        f"/orders/{ORDER_A_ID}/evidence/sign",
        json={"file_size_bytes": 500_000, "content_type": "image/jpeg"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["bucket"] == "order-evidence"
    assert body["path"].startswith(f"orders/{CUSTOMER_A_ID}/{ORDER_A_ID}/evidence-")
    assert body["token"] == "abc"
    assert recorder["bucket"] == "order-evidence"


def test_other_customer_gets_404() -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    client = _make_client(customer_id=CUSTOMER_B_ID, fake=fake)

    response = client.post(f"/orders/{ORDER_A_ID}/confirm-received")
    assert response.status_code == 404


def test_support_email_renders_with_the_shoppers_words_escaped() -> None:
    from app.services.notifications.adapters.email import render_email_html

    subject, html_body, _, _ = render_email_html(
        "admin_order_support_request",
        payload={
            "order_reference": "DDDDDDDD",
            "category": "Something else",
            "description_preview": "<script>alert(1)</script> hello",
        },
    )
    assert "DDDDDDDD" in subject
    assert "Something else" in html_body
    assert "<script>" not in html_body and "&lt;script&gt;" in html_body


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_faulty_without_a_photo_reaches_support_instead_of_failing(
    _mock_window: MagicMock,
) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    with (
        patch("app.routers.order_confirmation.lane1_service.create_lane1_return") as create,
        patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support,
    ):
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem",
            json={"category": "faulty", "description": "Cracked", "evidence_paths": []},
        )
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    create.assert_not_called()
    support.assert_called_once()


def _report_to_support_for_item(
    *, items: tuple[str, ...], chosen: str | None, guard: Any = None, open_return: bool = False
) -> tuple[Any, MagicMock, MagicMock]:
    """Post a faulty report with a photo and return (response, create-return mock, support mock)."""
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, *items)
    if open_return:
        fake.tables["returns"].rows.append(
            {"id": "ret-open", "order_item_id": chosen or items[0], "status": "requested"}
        )
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    body = _faulty_body(**({"order_item_id": chosen} if chosen else {}))
    with (
        patch("app.routers.order_confirmation.assert_not_offer_gift", side_effect=guard),
        patch("app.routers.order_confirmation.lane1_service.create_lane1_return") as create,
        patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support,
    ):
        response = client.post(f"/orders/{ORDER_A_ID}/report-problem", json=body)
    return response, create, support


def _refuse(code: str) -> Any:
    from app.errors import AppError

    def refuse(*_a: Any, **_k: Any) -> None:
        raise AppError(code=code, message="no", http_status=409)

    return refuse


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("returns.offer_gift_not_returnable", "free gift"),
        ("returns.offer_service_not_returnable", "bundle service line"),
    ],
)
@pytest.mark.parametrize("several", [True, False])
def test_a_gift_or_bundle_service_line_reaches_support_not_an_error(
    _mock_window: MagicMock, code: str, reason: str, several: bool
) -> None:
    items = (ITEM_1, ITEM_2) if several else (ITEM_1,)
    response, create, support = _report_to_support_for_item(
        items=items, chosen=ITEM_1 if several else None, guard=_refuse(code)
    )
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    create.assert_not_called()
    support.assert_called_once()
    sent = support.call_args.kwargs["description"]
    assert reason in sent
    assert "Item e1" in sent
    assert sent.endswith("Screen cracked")  # the buyer's own words, unchanged


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
@pytest.mark.parametrize("several", [True, False])
def test_an_item_with_a_return_already_open_reaches_support_not_an_error(
    _mock_window: MagicMock, several: bool
) -> None:
    items = (ITEM_1, ITEM_2) if several else (ITEM_1,)
    response, create, support = _report_to_support_for_item(
        items=items, chosen=ITEM_1 if several else None, open_return=True
    )
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    create.assert_not_called()
    support.assert_called_once()
    assert "a return was already started" in support.call_args.kwargs["description"]


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_two_taps_at_once_do_not_end_in_an_error(_mock_window: MagicMock) -> None:
    """The other tap files the return between our check and our insert: still not an error."""
    from app.errors import AppError

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1, ITEM_2)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)

    def lose_the_race(*_a: Any, **_k: Any) -> None:
        fake.tables["returns"].rows.append(
            {"id": "ret-1", "order_item_id": ITEM_1, "status": "requested"}
        )
        raise AppError(code="validation_error", message="open", http_status=409)

    with (
        patch(
            "app.routers.order_confirmation.lane1_service.create_lane1_return",
            side_effect=lose_the_race,
        ),
        patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support,
    ):
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body(order_item_id=ITEM_1)
        )
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    support.assert_called_once()


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_an_item_in_a_dispute_goes_to_support_not_to_an_error(_mock_window: MagicMock) -> None:
    from app.errors import AppError

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    with (
        patch(
            "app.routers.order_confirmation.lane1_service.create_lane1_return",
            side_effect=AppError(code="return_item_in_dispute", message="d", http_status=409),
        ),
        patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support,
    ):
        response = client.post(f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body())
    assert response.status_code == 200, response.text
    assert response.json()["route"] == "support"
    support.assert_called_once()
    assert "dispute" in support.call_args.kwargs["description"]


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_a_real_conflict_that_is_not_an_open_return_still_errors(_mock_window: MagicMock) -> None:
    from app.errors import AppError

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    with patch(
        "app.routers.order_confirmation.lane1_service.create_lane1_return",
        side_effect=AppError(code="validation_error", message="other", http_status=409),
    ):
        response = client.post(f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body())
    assert response.status_code == 409


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_support_names_the_item_even_when_it_has_no_saved_title(_mock_window: MagicMock) -> None:
    """Most product lines have no title_snapshot; the listing's own title is used instead."""
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    fake.tables["order_items"].rows.extend(
        [
            {"id": ITEM_1, "order_id": ORDER_A_ID, "title_snapshot": None},
            {"id": ITEM_2, "order_id": ORDER_A_ID, "title_snapshot": None},
        ]
    )
    fake.tables["returns"].rows.append(
        {"id": "ret-open", "order_item_id": ITEM_1, "status": "requested"}
    )
    fake.tables["order_item_products"].rows.append(
        {
            "order_item_id": ITEM_1,
            "vendor_listings": {
                "id": "l1",
                "title_override": None,
                "products": {"name": "Toaster"},
            },
        }
    )
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    with patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support:
        response = client.post(
            f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body(order_item_id=ITEM_1)
        )
    assert response.status_code == 200, response.text
    assert "Item: Toaster (" in support.call_args.kwargs["description"]


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_a_report_without_a_photo_still_names_the_item(_mock_window: MagicMock) -> None:
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1, ITEM_2)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    with patch("app.routers.order_confirmation.queue_support_request", return_value=1) as support:
        for item in (ITEM_1, ITEM_2):
            client.post(
                f"/orders/{ORDER_A_ID}/report-problem",
                json=_faulty_body(order_item_id=item, evidence_paths=[]),
            )
    assert support.call_count == 2
    first, second = (c.kwargs for c in support.call_args_list)
    assert "no photo sent" in first["description"]
    assert first["request_id"] != second["request_id"]  # two items, two requests


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_pressing_send_twice_is_one_support_request_per_item(_mock_window: MagicMock) -> None:
    keys: list[str] = []

    def fake_queue(**kwargs: Any) -> int:
        keys.append(kwargs["request_id"])
        return 1

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    _seed_items(fake, ITEM_1, ITEM_2)
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    with (
        patch(
            "app.routers.order_confirmation.assert_not_offer_gift",
            side_effect=_refuse("returns.offer_gift_not_returnable"),
        ),
        patch("app.routers.order_confirmation.queue_support_request", side_effect=fake_queue),
    ):
        for item in (ITEM_1, ITEM_1, ITEM_2):
            client.post(
                f"/orders/{ORDER_A_ID}/report-problem", json=_faulty_body(order_item_id=item)
            )
    assert keys[0] == keys[1] != keys[2]


def test_the_same_report_twice_is_one_support_request() -> None:
    from app.routers.order_confirmation import ProblemCategory  # noqa: F401
    from app.services.orders import support_request_alert as mod

    keys: list[str] = []

    def fake_queue(**kwargs: Any) -> int:
        keys.append(kwargs["request_id"])
        return 1

    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    body = {"category": "other", "description": "Need help", "evidence_paths": []}
    with patch("app.routers.order_confirmation.queue_support_request", side_effect=fake_queue):
        client.post(f"/orders/{ORDER_A_ID}/report-problem", json=body)
        client.post(f"/orders/{ORDER_A_ID}/report-problem", json=body)
        client.post(
            f"/orders/{ORDER_A_ID}/report-problem", json={**body, "description": "Another thing"}
        )
    assert keys[0] == keys[1] != keys[2]
    assert mod.MAX_DESCRIPTION_CHARS == 2500


def test_report_problem_uses_the_stricter_write_limit() -> None:
    from app.core.ratelimit_policies import POLICIES, SENSITIVE_WRITE

    assert POLICIES["POST /orders/{order_id}/report-problem"] is SENSITIVE_WRITE


@patch("app.routers.order_confirmation._within_report_window", return_value=True)
def test_support_line_tells_a_gift_from_the_paid_item_and_shows_size(
    _mock_window: MagicMock,
) -> None:
    """Same title on two lines: the gift is marked, the paid one carries its size."""
    fake = FakeSupabaseClient()
    _seed_order(fake, order_id=ORDER_A_ID, customer_id=CUSTOMER_A_ID, status="delivered")
    fake.tables["order_items"].rows.extend(
        [
            {
                "id": ITEM_1,
                "order_id": ORDER_A_ID,
                "title_snapshot": "T-shirt",
                "is_offer_gift": False,
                "order_item_products": [
                    {"variant_snapshot": {"options": [{"group": "Size", "value": "M"}]}}
                ],
            },
            {
                "id": ITEM_2,
                "order_id": ORDER_A_ID,
                "title_snapshot": "T-shirt",
                "is_offer_gift": True,
            },
        ]
    )
    client = _make_client(customer_id=CUSTOMER_A_ID, fake=fake)
    sent: dict[str, str] = {}
    for item_id in (ITEM_1, ITEM_2):
        with patch(
            "app.routers.order_confirmation.queue_support_request", return_value=1
        ) as support:
            body = _faulty_body(order_item_id=item_id, evidence_paths=[])
            response = client.post(f"/orders/{ORDER_A_ID}/report-problem", json=body)
        assert response.status_code == 200, response.text
        sent[item_id] = support.call_args.kwargs["description"]
    assert "Item: T-shirt (Size: M) (no photo sent)" in sent[ITEM_1]
    assert "[free gift]" not in sent[ITEM_1]
    assert "Item: T-shirt [free gift] (no photo sent)" in sent[ITEM_2]


def test_a_full_length_report_survives_the_support_email_preview() -> None:
    from app.services.orders.support_request_alert import support_request_alert_sql

    words = "w" * 2000
    line = (
        "Item: " + "T" * 200 + " (Size: M) [free gift] (a return was already started for this item)"
    )
    sql = support_request_alert_sql(
        request_id="11111111-1111-1111-1111-111111111111",
        order_id=ORDER_A_ID,
        order_reference="ABC123",
        category_label="Wrong item",
        description=f"{line}\n\n{words}",
        evidence_count=0,
    )
    assert words in sql
