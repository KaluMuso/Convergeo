"""POST /orders: COD phone rule (pilot decision A) and the K500 cap with the flag on."""

from __future__ import annotations

from collections.abc import Generator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from fastapi.testclient import TestClient

CUSTOMER_ID = "11111111-1111-1111-1111-111111111111"
SESSION_ID = "cccccccc-cccc-cccc-cccc-cccccccccccc"
BODY = {
    "session_id": SESSION_ID,
    "idempotency_key": "-".join(["test", "order", "0001", "0002"]),
    "method": "cod",
}
ENDPOINT = "/orders"


class _Query:
    def __init__(self, data: Any) -> None:
        self._data = data

    def __getattr__(self, _name: str) -> Any:
        return lambda *a, **k: self

    def execute(self) -> Any:
        return SimpleNamespace(data=self._data)


class _FlagQuery(_Query):
    def __init__(self, flags: dict[str, bool]) -> None:
        super().__init__(None)
        self._flags = flags
        self._name = ""

    def eq(self, _col: str, value: str) -> _FlagQuery:
        self._name = value
        return self

    def execute(self) -> Any:
        return SimpleNamespace(data={"enabled": self._flags.get(self._name, False)})


class _Client:
    def __init__(
        self, *, total: int, cod_flag: bool, contact_flag: bool, phone: str | None
    ) -> None:
        self.total = total
        self.flags = {
            "cod_unverified_contact_phone": cod_flag,
            "checkout_unverified_contact_phone": contact_flag,
        }
        self.phone = phone
        self.auth = SimpleNamespace(
            admin=SimpleNamespace(
                get_user_by_id=lambda _uid: SimpleNamespace(
                    user=SimpleNamespace(phone="", phone_confirmed_at=None)
                )
            )
        )

    def table(self, name: str) -> _Query:
        if name == "feature_flags":
            return _FlagQuery(self.flags)
        if name == "checkout_groups":
            return _Query(
                {
                    "total_ngwee": self.total,
                    "contact_phone": self.phone,
                    "fulfilment_choices": [],
                }
            )
        return _Query([])


@pytest.fixture
def post() -> Generator[Any, None, None]:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=CUSTOMER_ID, roles=frozenset({"customer"}), token="test-token"
    )

    def run(
        *,
        total: int = 10_000,
        cod_flag: bool = True,
        contact_flag: bool = True,
        phone: str | None = "+260971234567",
    ) -> Any:
        client = _Client(total=total, cod_flag=cod_flag, contact_flag=contact_flag, phone=phone)
        app.dependency_overrides[get_supabase_client] = lambda: SimpleNamespace(client=client)
        http = TestClient(app, raise_server_exceptions=False)
        ro = "app.routers.orders_create."
        with (
            patch(ro + "_ensure_session_active"),
            patch(ro + "replay_if_completed", return_value=None),
            patch(ro + "_load_cod_cap_ngwee", return_value=50_000),
            patch(ro + "get_user_client", return_value=MagicMock()),
            patch(ro + "_fetch_active_cart_by_user", side_effect=RuntimeError("past the gate")),
        ):
            return http.post(ENDPOINT, json=BODY)

    yield run
    app.dependency_overrides.clear()


def _refused_for_phone(response: Any) -> bool:
    return (
        response.status_code == 422
        and response.json()["error"]["code"] == "checkout.cod_requires_verified_phone"
    )


def test_flag_off_refuses_cod_with_typed_phone(post: Any) -> None:
    assert _refused_for_phone(post(cod_flag=False))


def test_flag_on_with_typed_phone_passes_the_phone_gate(post: Any) -> None:
    response = post()
    assert not _refused_for_phone(response)
    # Positive signal: the request got past the phone and cap gates and failed later, in
    # the cart lookup stub, with a non-422 response.
    assert response.status_code == 409, response.text


def test_flag_on_without_typed_phone_refused(post: Any) -> None:
    assert _refused_for_phone(post(phone=None))


def test_contact_flag_off_refuses_even_with_stored_number(post: Any) -> None:
    assert _refused_for_phone(post(contact_flag=False))


def test_cap_boundary_with_flag_on(post: Any) -> None:
    assert not _refused_for_phone(post(total=50_000))
    assert post(total=50_000).status_code == 409
    over = post(total=50_001)
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "checkout.cod_ineligible"
