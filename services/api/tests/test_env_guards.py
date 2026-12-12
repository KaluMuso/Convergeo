"""STG-01 environment isolation guards."""

from __future__ import annotations

import pytest
from app.core.env_guards import (
    PROD_API_HOST,
    PROD_N8N_HOST,
    PROD_SUPABASE_PROJECT_REF,
    STAGING_SUPABASE_PROJECT_REF,
    StagingIsolationError,
    assert_staging_api_host_isolated,
    assert_staging_lenco_destination,
    assert_staging_n8n_isolated,
    assert_staging_project_target,
    assert_staging_supabase_isolated,
    extract_supabase_project_ref,
    load_forbidden_identifiers_file,
    outbound_suppressed,
    payouts_suppressed,
    require_sandbox_payments,
)
from app.settings import get_settings
from fastapi.testclient import TestClient


def test_forbidden_file_sync() -> None:
    data = load_forbidden_identifiers_file()
    assert data.get("PROD_SUPABASE_PROJECT_REF") == PROD_SUPABASE_PROJECT_REF
    assert data.get("PROD_API_HOST") == PROD_API_HOST


def test_extract_supabase_project_ref() -> None:
    assert (
        extract_supabase_project_ref("https://dpadrlxukcjbewpqympu.supabase.co")
        == "dpadrlxukcjbewpqympu"
    )
    assert extract_supabase_project_ref("https://abcdefghij1234567890.supabase.co") == (
        "abcdefghij1234567890"
    )


def test_assert_staging_refuses_production_supabase() -> None:
    with pytest.raises(StagingIsolationError, match="production Supabase"):
        assert_staging_supabase_isolated(
            f"https://{PROD_SUPABASE_PROJECT_REF}.supabase.co",
            env="staging",
        )


def test_assert_staging_allows_other_supabase() -> None:
    assert_staging_supabase_isolated(
        "https://abcdefghij1234567890.supabase.co",
        env="staging",
    )


def test_assert_staging_project_target_exact() -> None:
    assert_staging_project_target(STAGING_SUPABASE_PROJECT_REF, require_exact=True)
    with pytest.raises(StagingIsolationError, match="production"):
        assert_staging_project_target(PROD_SUPABASE_PROJECT_REF, require_exact=True)
    with pytest.raises(StagingIsolationError, match="refusing non-staging"):
        assert_staging_project_target("abcdefghij1234567890", require_exact=True)


def test_assert_staging_refuses_production_api_host() -> None:
    with pytest.raises(StagingIsolationError, match="production API host"):
        assert_staging_api_host_isolated(PROD_API_HOST, env="staging")
    with pytest.raises(StagingIsolationError, match="production API host"):
        assert_staging_api_host_isolated("https://api.vergeo5.com", env="staging")


def test_assert_staging_allows_staging_api_host() -> None:
    assert_staging_api_host_isolated("api.staging.vergeo5.com", env="staging")


def test_guards_noop_outside_staging() -> None:
    assert_staging_supabase_isolated(
        f"https://{PROD_SUPABASE_PROJECT_REF}.supabase.co",
        env="production",
    )
    assert_staging_api_host_isolated(PROD_API_HOST, env="development")


def test_settings_staging_refuses_production_ref(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", f"https://{PROD_SUPABASE_PROJECT_REF}.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="production Supabase"):
        get_settings()


def test_settings_staging_refuses_production_api_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    monkeypatch.setenv("PUBLIC_API_HOST", "api.vergeo5.com")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="production API host"):
        get_settings()


def test_settings_staging_requires_sandbox_lenco(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.delenv("LENCO_ENV", raising=False)
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="LENCO_ENV=sandbox"):
        get_settings()


def test_settings_staging_accepts_isolated_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    monkeypatch.setenv("PUBLIC_API_HOST", "api.staging.vergeo5.com")
    monkeypatch.setenv("GIT_SHA", "abc1234")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.env == "staging"
    assert settings.git_sha == "abc1234"


def test_outbound_and_payouts_suppressed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.delenv("STAGING_ALLOW_OUTBOUND", raising=False)
    monkeypatch.delenv("STAGING_ALLOW_PAYOUTS", raising=False)
    assert outbound_suppressed(env="staging") is True
    assert payouts_suppressed(env="staging") is True
    monkeypatch.setenv("STAGING_ALLOW_OUTBOUND", "true")
    monkeypatch.setenv("STAGING_ALLOW_PAYOUTS", "1")
    # Clear any cached state — helpers read os.environ each call.
    assert outbound_suppressed() is False
    assert payouts_suppressed() is False


def test_require_sandbox_payments(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LENCO_ENV", raising=False)
    with pytest.raises(StagingIsolationError):
        require_sandbox_payments(env="staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    require_sandbox_payments(env="staging")


@pytest.mark.parametrize("label", ["", "production", "prod", "live", "preview", "mock", "dev"])
def test_staging_rejects_non_sandbox_lenco_labels(
    monkeypatch: pytest.MonkeyPatch, label: str
) -> None:
    monkeypatch.setenv("LENCO_ENV", label)
    with pytest.raises(StagingIsolationError, match="LENCO_ENV=sandbox"):
        require_sandbox_payments(env="staging")


@pytest.mark.parametrize(
    "url",
    [
        "https://api.lenco.co/access/v2",
        "https://api.lenco.co.evil.test/access/v2",
        "https://sandbox.lenco.co.evil.test/access/v2",
        "http://api.sandbox.lenco.co/access/v2",
        "https://api.sandbox.lenco.co:8443/access/v2",
        "https://user:pass@api.sandbox.lenco.co/access/v2",
        "https://api.sandbox.lenco.co/access/v2?target=production",
        "https://api.sandbox.lenco.co/access/v1",
        "",
    ],
)
def test_staging_rejects_non_sandbox_lenco_destinations(url: str) -> None:
    with pytest.raises(StagingIsolationError, match="sandbox /access/v2"):
        assert_staging_lenco_destination(url)


@pytest.mark.parametrize(
    "url",
    ["https://api.sandbox.lenco.co/access/v2", "https://sandbox.lenco.co/access/v2"],
)
def test_staging_accepts_known_lenco_sandbox_destinations(url: str) -> None:
    assert_staging_lenco_destination(url)


def test_settings_staging_rejects_production_lenco_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    monkeypatch.setenv("LENCO_SANDBOX_BASE_URL", "https://api.lenco.co/access/v2")
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="sandbox /access/v2"):
        get_settings()


def test_fingerprint_endpoint(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_SHA", "deadbeef")
    monkeypatch.setenv("API_IMAGE_TAG", "deadbeef")
    get_settings.cache_clear()
    # Recreate app settings by hitting endpoint on existing client — settings
    # already loaded at app create. Probe shape only on the shared client.
    response = client.get("/fingerprint")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "env" in body
    assert "git_sha" in body
    assert "supabase_project_ref" in body
    assert "service_role" not in str(body).lower()
    assert PROD_SUPABASE_PROJECT_REF not in body.get("supabase_project_ref", "")


def test_assert_staging_refuses_production_n8n_host() -> None:
    with pytest.raises(StagingIsolationError, match="production n8n host"):
        assert_staging_n8n_isolated(f"https://{PROD_N8N_HOST}/webhook/abc", env="staging")
    with pytest.raises(StagingIsolationError, match="production n8n host"):
        assert_staging_n8n_isolated(f"{PROD_N8N_HOST.upper()}:443/webhook/abc", env="staging")


def test_assert_staging_allows_empty_or_other_n8n() -> None:
    assert_staging_n8n_isolated("", env="staging")
    assert_staging_n8n_isolated("https://n8n.staging.vergeo5.com/webhook/x", env="staging")
    assert_staging_n8n_isolated(f"https://{PROD_N8N_HOST}/webhook/abc", env="production")


def test_settings_staging_refuses_production_n8n_webhook(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    monkeypatch.setenv("N8N_WEBHOOK_URL", f"https://{PROD_N8N_HOST}/webhook/abc")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="production n8n host"):
        get_settings()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    "url",
    [
        f"https://{PROD_N8N_HOST}./webhook/x",
        f"https://user:pw@{PROD_N8N_HOST}/webhook/x",
        f"{PROD_N8N_HOST}/webhook/x",
        f"HTTPS://{PROD_N8N_HOST.upper()}:5678/webhook/x",
        "https://",
        "://",
        "   /webhook/x",
    ],
)
def test_staging_refuses_prod_n8n_variants_and_unreadable_urls(url: str) -> None:
    with pytest.raises(StagingIsolationError):
        assert_staging_n8n_isolated(url, env="staging")


@pytest.mark.parametrize("env", ["development", "test", "production"])
def test_prod_n8n_host_allowed_outside_staging(env: str) -> None:
    assert_staging_n8n_isolated(f"https://{PROD_N8N_HOST}/webhook/x", env=env)


def test_settings_staging_accepts_staging_n8n_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://abcdefghij1234567890.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-key")
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LENCO_ENV", "sandbox")
    monkeypatch.setenv("N8N_WEBHOOK_URL", "https://n8n.staging.vergeo5.com/webhook/x")
    get_settings.cache_clear()
    assert get_settings().n8n_webhook_url.endswith("/webhook/x")
    get_settings.cache_clear()
