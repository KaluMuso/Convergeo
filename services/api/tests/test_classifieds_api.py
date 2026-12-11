"""Classifieds API — flag gate, scam filter, logbook, public phone snapshot."""

from __future__ import annotations

import json
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.core.auth import CurrentUser, get_current_user
from app.deps import get_supabase_client
from app.main import create_app
from app.routers.classifieds import public_payload_snapshot
from app.services.classifieds.serialize import assert_public_json_has_no_phone_or_vendor_id
from fastapi.testclient import TestClient

CUSTOMER = "11111111-1111-1111-1111-111111111111"
VENDOR_USER = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


class _Fake:
    def __init__(self) -> None:
        self.flag_on = False
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []
        self.tables: dict[str, list[dict[str, Any]]] = {}

    @property
    def client(self) -> _Fake:
        return self

    def table(self, name: str) -> _Table:
        return _Table(self, name)

    def rpc(self, name: str, params: dict[str, Any]) -> _Rpc:
        self.rpc_calls.append((name, params))
        return _Rpc(self, name)


class _Rpc:
    def __init__(self, owner: _Fake, name: str) -> None:
        self._owner = owner
        self._name = name

    def execute(self) -> MagicMock:
        if self._name == "classified_create_enquiry":
            return MagicMock(data="enq-1")
        if self._name == "bump_rate_counter":
            return MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}])
        return MagicMock(data=None)


class _Table:
    def __init__(self, owner: _Fake, name: str) -> None:
        self._owner = owner
        self._name = name
        self._filters: dict[str, Any] = {}

    def select(self, *_cols: str) -> _Table:
        return self

    def eq(self, key: str, value: Any) -> _Table:
        self._filters[key] = value
        return self

    def gt(self, key: str, value: Any) -> _Table:
        self._filters[f">{key}"] = value
        return self

    def order(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def limit(self, *_a: Any) -> _Table:
        return self

    def text_search(self, *_a: Any, **_k: Any) -> _Table:
        return self

    def lt(self, *_a: Any) -> _Table:
        return self

    def maybe_single(self) -> _Table:
        return self

    def execute(self) -> MagicMock:
        if self._name == "feature_flags" and self._filters.get("flag") == "classifieds_live":
            return MagicMock(data={"enabled": self._owner.flag_on})
        if self._name == "rate_counters":
            return MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}])
        return MagicMock(data=[])


@pytest.fixture
def client() -> Generator[tuple[TestClient, _Fake], None, None]:
    fake = _Fake()
    app = create_app()

    async def _user() -> CurrentUser:
        return CurrentUser(id=CUSTOMER, roles=frozenset({"customer"}), token="t")

    app.dependency_overrides[get_supabase_client] = lambda: fake
    app.dependency_overrides[get_current_user] = _user
    with TestClient(app) as http:
        yield http, fake
    app.dependency_overrides.clear()


def test_public_payload_snapshot_never_includes_phone() -> None:
    payload = public_payload_snapshot()
    assert_public_json_has_no_phone_or_vendor_id(payload)
    assert "seller_phone" not in json.dumps(payload)
    assert payload["seller_handle"].startswith("cls_")


def test_browse_fails_closed_when_flag_off(client: tuple[TestClient, _Fake]) -> None:
    http, fake = client
    fake.flag_on = False
    res = http.get("/classifieds")
    assert res.status_code == 404
    assert res.json()["error"]["details"]["message_key"] == "classifieds.errors.disabled"


def test_enquiry_blocks_phone_in_first_message(client: tuple[TestClient, _Fake]) -> None:
    http, fake = client
    fake.flag_on = True
    res = http.post(
        "/classifieds/aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/enquiries",
        json={"message": "Call me on 0971234567"},
    )
    assert res.status_code == 422
    assert res.json()["error"]["details"]["message_key"] == "classifieds.errors.contactInMessage"