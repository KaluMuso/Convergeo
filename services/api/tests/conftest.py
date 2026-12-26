from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
os.environ.setdefault("SUPABASE_ANON_KEY", "anon-key")
os.environ.setdefault("ENV", "development")
os.environ.setdefault("LOG_LEVEL", "WARNING")
# The payment kill switch defaults to OFF in production (safe by default). The
# test suite exercises the payment flows, so enable it here via the explicit
# production-ack path — this leaves LENCO_ENV untouched (base-url tests unaffected).
# The gate's own tests use monkeypatch to drive the disabled/sandbox/production
# states directly, overriding these defaults.
os.environ.setdefault("PAYMENTS_ENABLED", "true")
os.environ.setdefault("PAYMENTS_ALLOW_PRODUCTION", "true")

pytest_plugins = ["tests.support.prepaid_settlement", "tests.test_ledger"]


@pytest.fixture(autouse=True)
def whatsapp_guard_open_for_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Open the production WhatsApp guard so adapter tests can send. Guard tests
    (tests/test_whatsapp_prod_guard.py) override these to prove the closed default."""
    monkeypatch.setenv("WHATSAPP_SEND_ENABLED", "true")
    monkeypatch.setenv("WHATSAPP_PROD_ALLOWLIST", "*")


@pytest.fixture(autouse=True)
def reset_caches() -> Generator[None, None, None]:
    from app.settings import get_settings
    from app.supabase_client import get_supabase_service_client

    get_settings.cache_clear()
    get_supabase_service_client.cache_clear()
    yield
    get_settings.cache_clear()
    get_supabase_service_client.cache_clear()


@pytest.fixture(autouse=True)
def analytics_v2_flags_off() -> Generator[None, None, None]:
    """Pin the analytics_v2 DB flags OFF (their production default) so DB-free tests
    never query feature_flags. Tests exercising the v2 paths override explicitly."""
    from app.services.analytics import flags as analytics_flags

    analytics_flags.override_for_tests(analytics_flags.COLLECT_FLAG, False)
    analytics_flags.override_for_tests(analytics_flags.ROLLUPS_FLAG, False)
    yield
    analytics_flags.clear_cache()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    from app.errors import AppError
    from app.main import create_app

    app: FastAPI = create_app()

    @app.get("/test/app-error")
    async def raise_app_error() -> None:
        raise AppError("test_error", "Something went wrong", 418, {"field": "value"})

    @app.get("/test/unhandled")
    async def raise_unhandled() -> None:
        raise RuntimeError("secret database connection failed")

    @app.post("/test/validation")
    async def validation_endpoint(count: int) -> dict[str, int]:
        return {"count": count}

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def _clear_local_ttl_memo() -> Generator[None, None, None]:
    """Process-local public read-model memo must never leak between tests."""
    from app.core.local_ttl import clear_local

    clear_local()
    yield
    clear_local()


@pytest.fixture(autouse=True)
def _cash_on_delivery_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cash is off unless switched on. Tests about cash orders assume it is on; the switch
    itself is tested with the real reader in tests/test_cash_on_delivery_switch.py."""
    for target in (
        "app.services.pilot_gate.cash_on_delivery_on",
        "app.routers.checkout_payment.cash_on_delivery_on",
    ):
        monkeypatch.setattr(target, lambda _service_client: True)


@pytest.fixture(autouse=True)
def _ticket_payment_gate_open(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Payment-start unit fakes have no ticket-holds table; the gate has its own tests.

    ``tests/test_pilot_gate_payment.py`` exercises the real gate and is exempt.
    """
    if request.node.module.__name__.endswith("test_pilot_gate_payment"):
        return
    monkeypatch.setattr(
        "app.services.payments.initiate.require_events_live_for_group", lambda *_a, **_k: None
    )
