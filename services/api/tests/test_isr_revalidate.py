from __future__ import annotations

import json
import threading
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.services.cache import isr_revalidate as isr


@pytest.fixture(autouse=True)
def reset_coalesce() -> None:
    isr._reset_isr_coalesce_for_tests()
    yield
    isr._reset_isr_coalesce_for_tests()


def test_validate_revalidate_base_url_staging() -> None:
    ok = isr.validate_revalidate_base_url(
        "https://customer.staging.vergeo5.com",
        env="staging",
    )
    assert ok == "https://customer.staging.vergeo5.com"
    assert (
        isr.validate_revalidate_base_url("https://vergeo5.com", env="staging") is None
    )


def test_validate_revalidate_base_url_production() -> None:
    ok = isr.validate_revalidate_base_url("https://vergeo5.com", env="production")
    assert ok == "https://vergeo5.com"
    assert (
        isr.validate_revalidate_base_url(
            "https://customer.staging.vergeo5.com",
            env="production",
        )
        is None
    )


def test_flag_off_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_thread(target, args=(), kwargs=None, daemon=True):  # type: ignore[no-untyped-def]
        calls.append(args[0])

    monkeypatch.setattr(isr.threading, "Thread", fake_thread)
    service = MagicMock()
    with patch.object(isr, "flag_enabled", return_value=False):
        isr.enqueue_listing_isr_refresh_best_effort(service, "listing-1")
    assert calls == []


def test_coalesces_burst(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[str] = []

    class ImmediateThread:
        def __init__(self, target, args=(), kwargs=None, daemon=True):  # type: ignore[no-untyped-def]
            self._target = target
            self._args = args

        def start(self) -> None:
            started.append(self._args[0])
            self._target(*self._args)

    monkeypatch.setattr(isr.threading, "Thread", ImmediateThread)
    monkeypatch.setenv("REVALIDATE_SECRET", "x" * 32)
    monkeypatch.setenv("REVALIDATE_BASE_URL", "https://customer.staging.vergeo5.com")
    monkeypatch.setenv("ENV", "staging")

    with patch.object(isr, "flag_enabled", return_value=True), patch.object(
        isr,
        "_post_revalidate",
    ) as post:
        service = MagicMock()
        isr.enqueue_listing_isr_refresh_best_effort(service, "listing-a")
        isr.enqueue_listing_isr_refresh_best_effort(service, "listing-a")
        time.sleep(0.01)
    assert started.count("listing-a") == 1
    post.assert_called_once()


def test_price_change_triggers_post(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[tuple[str, list[str]]] = []

    def fake_post(origin: str, tags: list[str]) -> None:
        captured.append((origin, tags))

    monkeypatch.setattr(isr, "_post_revalidate", fake_post)
    monkeypatch.setenv("REVALIDATE_SECRET", "test-secret-1234567890")
    monkeypatch.setenv("REVALIDATE_BASE_URL", "https://vergeo5.com")
    monkeypatch.setenv("ENV", "production")

    tags = isr.ListingRefreshTags(
        listing_id="l1",
        product_id="p1",
        product_slug="slug-1",
        vendor_id="v1",
        vendor_slug="shop",
        category_id="c1",
    )
    with patch.object(isr, "load_listing_refresh_tags", return_value=tags):
        isr._send_listing_refresh("l1")
    assert captured
    assert "listing:l1" in captured[0][1]


def test_post_revalidate_never_logs_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("REVALIDATE_SECRET", "super-secret-value-never-log")
    monkeypatch.setenv("REVALIDATE_BASE_URL", "https://vergeo5.com")
    monkeypatch.setenv("ENV", "production")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=request)

    transport = httpx.MockTransport(handler)
    with patch("httpx.Client") as client_cls:
        client_cls.return_value.__enter__.return_value = httpx.Client(transport=transport)
        with caplog.at_level("WARNING"):
            isr._post_revalidate("https://vergeo5.com", ["listing:abc"])
    assert "super-secret" not in caplog.text