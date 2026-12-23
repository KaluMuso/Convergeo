from __future__ import annotations

import os
import re
from typing import Annotated

import httpx
from app.core.env_guards import extract_supabase_project_ref, outbound_suppressed
from app.core.upstream import (
    UpstreamFailureKind,
    classify_httpx_error,
    log_upstream_failure,
)
from app.services.notifications.staging_allowlist import load_allowlist
from app.settings import get_settings
from fastapi import APIRouter, Query

router = APIRouter(tags=["health"])

_READINESS_TIMEOUT = httpx.Timeout(connect=1.0, read=1.0, write=1.0, pool=1.0)
# Cheap, read-only PostgREST probe against a stable baseline relation seeded in
# 0008_config.sql — avoids the obsolete anon-key GET /rest/v1/ OpenAPI root
# (Supabase removed anon schema access in 2026; HTTP 401 there is not a Data API outage).
_SUPABASE_READINESS_PATH = "/rest/v1/platform_config"
_SUPABASE_READINESS_QUERY = "select=key&limit=1"
_BUILD_IDENTIFIER_RE = re.compile(r"^(?:[0-9a-f]{7,64}|sha256:[0-9a-f]{64})$")


def _safe_build_identifier(value: str) -> str:
    """Expose only a deliberately non-secret, bounded build identifier."""

    candidate = value.strip()
    return candidate if _BUILD_IDENTIFIER_RE.fullmatch(candidate) else "unknown"


@router.api_route("/healthz", methods=["GET", "HEAD"])
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health")
async def health() -> dict[str, str]:
    """Public liveness alias for external uptime monitors (keyword ``ok``).

    UptimeRobot and the observability docs probe ``/health``; the API otherwise
    exposes only ``/healthz``/``/readyz`` and Caddy does not rewrite, so an
    unaliased ``/health`` 404s and reads as perpetual downtime.
    """
    return {"status": "ok"}


@router.get("/fingerprint")
async def fingerprint() -> dict[str, str | int]:
    """Non-secret environment fingerprint for staging/production auditability.

    Contains no credentials. Supabase project ref is a public identifier used
    only to prove staging ≠ production.
    """
    settings = get_settings()
    git_sha = _safe_build_identifier(settings.git_sha or settings.sentry_release)
    image_tag = _safe_build_identifier(settings.api_image_tag)
    build_id = git_sha if git_sha != "unknown" else image_tag
    project_ref = extract_supabase_project_ref(settings.supabase_url) or "unknown"
    body: dict[str, str | int] = {
        "status": "ok",
        "env": settings.env,
        "git_sha": git_sha,
        "image_tag": image_tag,
        "build_id": build_id,
        "supabase_project_ref": project_ref,
    }
    if settings.env == "staging":
        # Lets the staging operation prove, from the deployed candidate itself,
        # that staging cannot message real people. Reports the mode and a count
        # only: never a phone number or email address.
        suppressed = outbound_suppressed(env=settings.env)
        body["outbound_mode"] = "suppressed" if suppressed else "allowlisted"
        body["outbound_allowlist_size"] = 0 if suppressed else len(load_allowlist())
    return body


def _supabase_readiness_url(supabase_url: str) -> str:
    base = supabase_url.rstrip("/")
    return f"{base}{_SUPABASE_READINESS_PATH}?{_SUPABASE_READINESS_QUERY}"


def _supabase_readiness_headers(service_role_key: str) -> dict[str, str]:
    return {
        "apikey": service_role_key,
        "Authorization": f"Bearer {service_role_key}",
    }


async def _supabase_reachable() -> bool:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=_READINESS_TIMEOUT) as client:
            response = await client.get(
                _supabase_readiness_url(settings.supabase_url),
                headers=_supabase_readiness_headers(settings.supabase_service_role_key),
            )
            if response.is_success:
                return True
            log_upstream_failure(
                dependency="supabase_rest",
                failure_kind=UpstreamFailureKind.UNEXPECTED_STATUS,
                status_code=response.status_code,
            )
    except httpx.HTTPError as exc:
        log_upstream_failure(
            dependency="supabase_rest",
            failure_kind=classify_httpx_error(exc),
        )
    except Exception:
        # Do not log exception text: it may contain external details. The bounded
        # label still proves readiness was not established.
        log_upstream_failure(
            dependency="supabase_rest",
            failure_kind=UpstreamFailureKind.UNKNOWN,
        )
    return False


async def _search_vector_rpc_present() -> bool:
    """Probe that ``search_rrf`` is callable (FTS + trgm + optional vector lanes)."""
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=_READINESS_TIMEOUT) as client:
            response = await client.post(
                f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/search_rrf",
                headers={
                    "apikey": settings.supabase_service_role_key,
                    "Authorization": f"Bearer {settings.supabase_service_role_key}",
                    "Content-Type": "application/json",
                    "Prefer": "return=minimal",
                },
                json={"query": "", "filters": {}},
            )
            if response.is_success:
                return True
            log_upstream_failure(
                dependency="supabase_search_rpc",
                failure_kind=UpstreamFailureKind.UNEXPECTED_STATUS,
                status_code=response.status_code,
            )
    except httpx.HTTPError as exc:
        log_upstream_failure(
            dependency="supabase_search_rpc",
            failure_kind=classify_httpx_error(exc),
        )
    except Exception:
        log_upstream_failure(
            dependency="supabase_search_rpc",
            failure_kind=UpstreamFailureKind.UNKNOWN,
        )
        return False
    return False


def _search_embedding_configured() -> bool:
    return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


@router.api_route("/readyz", methods=["GET", "HEAD"])
async def readyz(checks: Annotated[str | None, Query()] = None) -> dict[str, str]:
    """Readiness probe.

    Overall ``status`` reflects **only** the critical dependency (Supabase). Search
    has a graceful FTS fallback (``run_search`` never returns empty when the vector
    leg is down), so search health is **informational** and must NOT flip the
    platform to unready — the ``/readyz`` ``ok`` keyword is the black-box contract
    UptimeRobot and ``scripts/ops/verify_live.sh`` (G1) depend on.

    The vector-RPC probe runs a real ``search_rrf`` call, so it is **opt-in** via
    ``?checks=search`` to keep the 60s uptime probe cheap and side-effect-free;
    otherwise ``search_rpc`` reports ``unchecked``.
    """
    supabase_ok = await _supabase_reachable()
    search_embedding_ok = _search_embedding_configured()

    search_rpc_state = "unchecked"
    if checks == "search":
        search_rpc_state = "ok" if await _search_vector_rpc_present() else "degraded"

    overall_ok = supabase_ok
    return {
        "status": "ok" if overall_ok else "degraded",
        "supabase": "ok" if supabase_ok else "degraded",
        "search_rpc": search_rpc_state,
        "search_embedding": "ok" if search_embedding_ok else "degraded",
    }
