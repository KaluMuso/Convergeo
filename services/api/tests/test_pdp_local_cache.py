"""Product-page local memo: reused within TTL, expires, and never reaches money paths."""

from __future__ import annotations

import pathlib
from typing import Any

import pytest
from app.core import local_ttl
from app.routers import comparison as comparison_router
from app.routers import products as products_router
from fastapi import Response


class _Svc:
    client = object()


def _fake_response(**_: Any) -> Any:
    return products_router.ProductDetailResponse.model_construct()


def test_detail_built_once_within_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def build(_client: Any, _slug: str) -> Any:
        calls["n"] += 1
        return _fake_response()

    monkeypatch.setattr(products_router, "build_product_detail", build)
    for _ in range(3):
        products_router.get_product("slug-a", Response(), _Svc())  # type: ignore[arg-type]
    assert calls["n"] == 1
    products_router.get_product("slug-b", Response(), _Svc())  # type: ignore[arg-type]
    assert calls["n"] == 2


def test_detail_rebuilt_after_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def build(_client: Any, _slug: str) -> Any:
        calls["n"] += 1
        return _fake_response()

    monkeypatch.setattr(products_router, "build_product_detail", build)
    products_router.get_product("slug-a", Response(), _Svc())  # type: ignore[arg-type]
    local_ttl.clear_local()  # equivalent to TTL expiry
    products_router.get_product("slug-a", Response(), _Svc())  # type: ignore[arg-type]
    assert calls["n"] == 2


def test_errors_and_redirects_are_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.responses import RedirectResponse

    seq: list[Any] = [RedirectResponse("/x"), _fake_response()]
    monkeypatch.setattr(products_router, "build_product_detail", lambda *_a: seq.pop(0))
    first = products_router.get_product("old", Response(), _Svc())  # type: ignore[arg-type]
    assert isinstance(first, RedirectResponse)
    second = products_router.get_product("old", Response(), _Svc())  # type: ignore[arg-type]
    assert not isinstance(second, RedirectResponse)


def test_comparison_memoised(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def build(_client: Any, _slug: str) -> Any:
        calls["n"] += 1
        return comparison_router.ComparisonResponse.model_construct()

    monkeypatch.setattr(comparison_router, "build_comparison", build)
    for _ in range(2):
        comparison_router.get_product_comparison("s", Response(), _Svc())  # type: ignore[arg-type]
    assert calls["n"] == 1


def test_money_paths_never_use_the_memo() -> None:
    app_dir = pathlib.Path(__file__).resolve().parents[1] / "app"
    allowed = {"routers/products.py", "routers/comparison.py", "core/local_ttl.py"}
    offenders = [
        str(p.relative_to(app_dir))
        for p in app_dir.rglob("*.py")
        if "local_ttl" in p.read_text() and str(p.relative_to(app_dir)) not in allowed
    ]
    assert offenders == []
