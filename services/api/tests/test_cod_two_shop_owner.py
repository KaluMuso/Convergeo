"""#1959: cash collection endpoints for an owner of two shops (no X-Vendor-Branch header)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.deps import get_supabase_client
from app.main import create_app
from app.services.payments.cod import CodCollectionResult, CodRefusalResult
from fastapi.testclient import TestClient

OWNER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_OWNER_ID = "22222222-2222-2222-2222-222222222222"
SHOP_1 = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SHOP_2 = "a2a2a2a2-a2a2-a2a2-a2a2-a2a2a2a2a2a2"
OTHER_SHOP = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ORDER_SHOP_1 = "dddddddd-dddd-dddd-dddd-dddddddddddd"
ORDER_SHOP_2 = "d2d2d2d2-d2d2-d2d2-d2d2-d2d2d2d2d2d2"
ORDER_OTHER = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"
HEADERS = {"Authorization": "Bearer owner-token"}
BODY = {"note": "Cash counted at the counter"}

CONFIRM = "/vendor/orders/{}/cod/confirm-collection"
REFUSE = "/vendor/orders/{}/cod/refuse-collection"


class _Query:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._maybe_single = False

    def select(self, *_args: Any, **_kwargs: Any) -> _Query:
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self._rows = [row for row in self._rows if row.get(column) == value]
        return self

    def maybe_single(self) -> _Query:
        self._maybe_single = True
        return self

    def execute(self) -> MagicMock:
        if self._maybe_single:
            if len(self._rows) > 1:
                # PostgREST answers 406 ("more than one row") for .maybe_single().
                raise RuntimeError("PGRST116: JSON object requested, multiple rows returned")
            return MagicMock(data=self._rows[0] if self._rows else None)
        return MagicMock(data=list(self._rows))


class _Client:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "vendors": [
                {"id": SHOP_1, "owner_user_id": OWNER_ID},
                {"id": SHOP_2, "owner_user_id": OWNER_ID},
                {"id": OTHER_SHOP, "owner_user_id": OTHER_OWNER_ID},
            ],
            "orders": [
                {"id": ORDER_SHOP_1, "vendor_id": SHOP_1},
                {"id": ORDER_SHOP_2, "vendor_id": SHOP_2},
                {"id": ORDER_OTHER, "vendor_id": OTHER_SHOP},
            ],
        }

    def table(self, name: str) -> _Query:
        return _Query(list(self.tables[name]))


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, MagicMock, MagicMock]]:
    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": OWNER_ID, "exp": 9_999_999_999},
    )
    monkeypatch.setattr(
        "app.core.auth._load_user_roles", lambda uid, service_client: frozenset({"vendor"})
    )
    wrapper = MagicMock()
    wrapper.client = _Client()
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    confirm = MagicMock(
        side_effect=lambda **kw: CodCollectionResult(
            order_id=kw["order_id"],
            collectable_ngwee=10_000,
            commission_ngwee=800,
            net_vendor_ngwee=9_200,
            transaction_ids=("t1",),
            created=True,
        )
    )
    refuse = MagicMock(
        side_effect=lambda **kw: CodRefusalResult(
            order_id=kw["order_id"],
            collectable_ngwee=10_000,
            reversal_transaction_id="t2",
            from_status="delivered",
            to_status="cancelled",
            created=True,
        )
    )
    with (
        patch("app.routers.cod.confirm_cod_collection", confirm),
        patch("app.routers.cod.refuse_cod_collection", refuse),
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        yield client, confirm, refuse
    app.dependency_overrides.clear()


@pytest.mark.parametrize("path", [CONFIRM, REFUSE])
@pytest.mark.parametrize("order_id", [ORDER_SHOP_1, ORDER_SHOP_2])
def test_two_shop_owner_acts_on_either_shops_order_without_branch_header(
    api: tuple[TestClient, MagicMock, MagicMock], path: str, order_id: str
) -> None:
    client, confirm, refuse = api
    response = client.post(path.format(order_id), json=BODY, headers=HEADERS)
    assert response.status_code == 200, response.text
    called = confirm if path == CONFIRM else refuse
    called.assert_called_once()
    # The booking is asked for exactly the order in the URL, nothing else.
    assert called.call_args.kwargs["order_id"] == order_id
    assert called.call_args.kwargs["actor_id"] == OWNER_ID


@pytest.mark.parametrize("path", [CONFIRM, REFUSE])
def test_two_shop_owner_cannot_act_on_another_owners_order(
    api: tuple[TestClient, MagicMock, MagicMock], path: str
) -> None:
    client, confirm, refuse = api
    response = client.post(path.format(ORDER_OTHER), json=BODY, headers=HEADERS)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "forbidden"
    confirm.assert_not_called()
    refuse.assert_not_called()


@pytest.mark.parametrize("path", [CONFIRM, REFUSE])
def test_header_naming_a_shop_the_user_does_not_own_grants_nothing(
    api: tuple[TestClient, MagicMock, MagicMock], path: str
) -> None:
    client, confirm, refuse = api
    for order_id in (ORDER_OTHER, ORDER_SHOP_1):
        response = client.post(
            path.format(order_id), json=BODY, headers={**HEADERS, "X-Vendor-Branch": OTHER_SHOP}
        )
        assert response.status_code == 403, response.text
    confirm.assert_not_called()
    refuse.assert_not_called()


@pytest.mark.parametrize("path", [CONFIRM, REFUSE])
def test_unknown_order_is_404_not_500(
    api: tuple[TestClient, MagicMock, MagicMock], path: str
) -> None:
    client, confirm, refuse = api
    response = client.post(
        path.format("99999999-9999-9999-9999-999999999999"), json=BODY, headers=HEADERS
    )
    assert response.status_code == 404, response.text
    confirm.assert_not_called()
    refuse.assert_not_called()


@pytest.mark.parametrize("path", [CONFIRM, REFUSE])
def test_header_naming_the_owners_other_shop_cannot_act_on_this_shops_order(
    api: tuple[TestClient, MagicMock, MagicMock], path: str
) -> None:
    client, confirm, refuse = api
    # The owner owns both shops, but the header picks SHOP_2 while the order is SHOP_1's.
    response = client.post(
        path.format(ORDER_SHOP_1), json=BODY, headers={**HEADERS, "X-Vendor-Branch": SHOP_2}
    )
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "forbidden"
    confirm.assert_not_called()
    refuse.assert_not_called()


def test_repeat_confirmation_reports_a_replay_and_asks_for_the_same_single_booking(
    api: tuple[TestClient, MagicMock, MagicMock],
) -> None:
    client, confirm, _refuse = api
    confirm.side_effect = [
        CodCollectionResult(
            order_id=ORDER_SHOP_2,
            collectable_ngwee=10_000,
            commission_ngwee=800,
            net_vendor_ngwee=9_200,
            transaction_ids=("t1",),
            created=created,
        )
        for created in (True, False)
    ]
    first = client.post(CONFIRM.format(ORDER_SHOP_2), json=BODY, headers=HEADERS)
    second = client.post(CONFIRM.format(ORDER_SHOP_2), json=BODY, headers=HEADERS)
    assert first.status_code == second.status_code == 200
    assert first.json()["idempotent_replay"] is False
    assert second.json()["idempotent_replay"] is True
    # Same transaction both times: the router adds no booking of its own. That the ledger
    # holds exactly one booking is proven against Postgres by
    # test_cod.py::test_double_confirm_is_idempotent.
    assert first.json()["transaction_ids"] == second.json()["transaction_ids"] == ["t1"]
    assert [c.kwargs["order_id"] for c in confirm.call_args_list] == [ORDER_SHOP_2] * 2
