"""Public shop directory reads are rate limited per IP (hardening).

Fails on the old code: the three GET routes never called ``bump_rate_counter``.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from app.main import create_app
from fastapi.testclient import TestClient


class _Resp:
    def __init__(self, data: list[dict[str, Any]]) -> None:
        self.data = data


class _Rpc:
    def __init__(self, resp: _Resp | Exception) -> None:
        self._resp = resp

    def execute(self) -> _Resp:
        if isinstance(self._resp, Exception):
            raise self._resp
        return self._resp


class _Store:
    """Rate-counter RPC only; any table read returns an empty result."""

    def __init__(self, allowed: bool | Exception) -> None:
        self.allowed = allowed
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []

    def rpc(self, name: str, params: dict[str, Any]) -> _Rpc:
        self.rpc_calls.append((name, params))
        if isinstance(self.allowed, Exception):
            return _Rpc(self.allowed)
        return _Rpc(_Resp([{"allowed": self.allowed, "retry_after_seconds": 7}]))

    def table(self, _name: str) -> Any:
        raise AssertionError("a denied request must not read any table")


class _Empty:
    def execute(self) -> _Resp:
        return _Resp([])

    def __getattr__(self, _n: str) -> Any:
        return lambda *a, **k: self


def _client(store: _Store) -> Generator[TestClient, None, None]:
    class _Svc:
        client = store

    svc = _Svc()
    with (
        patch("app.deps.get_supabase_service_client", return_value=svc),
        patch("app.supabase_client.get_supabase_service_client", return_value=svc),
    ):
        with TestClient(create_app(), raise_server_exceptions=False) as tc:
            yield tc


@pytest.fixture
def denied() -> Generator[tuple[TestClient, _Store], None, None]:
    store = _Store(False)
    for tc in _client(store):
        yield tc, store


@pytest.mark.parametrize(
    "path",
    ["/directory", "/directory/some-shop", "/directory/some-shop/elsewhere"],
)
def test_directory_reads_return_429_when_over_limit(
    denied: tuple[TestClient, _Store], path: str
) -> None:
    tc, store = denied
    response = tc.get(path)
    assert response.status_code == 429
    assert store.rpc_calls, "limiter was never consulted"
    name, params = store.rpc_calls[0]
    assert name == "bump_rate_counter"
    assert params["p_scope"] == "discovery_read_ip"  # registered scope, no migration
    assert params["p_key"].startswith("directory:")
    assert params["p_limit"] == 240


def test_limiter_outage_does_not_blank_the_directory() -> None:
    class _OutageStore(_Store):
        def table(self, _name: str) -> Any:
            return _Empty()

    store = _OutageStore(RuntimeError("rpc down"))
    for tc in _client(store):
        assert tc.get("/directory").status_code == 200
