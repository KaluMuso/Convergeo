"""Feature flags for catalog duplicate hints and listing pre-check (default off)."""

from __future__ import annotations

from typing import Any

from app.services.admin_category_ai.guard import assert_admin_ai_enabled

FLAG_DUPLICATE = "ai_catalog_duplicate_check"
FLAG_PRECHECK = "ai_listing_precheck"


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    return data if isinstance(data, dict) else None


def is_feature_enabled(client: Any, flag: str) -> bool:
    try:
        row = _single_row(
            client.table("feature_flags")
            .select("enabled")
            .eq("flag", flag)
            .maybe_single()
            .execute()
        )
    except Exception:
        return False
    return bool(row and row.get("enabled"))


def is_duplicate_check_enabled(client: Any) -> bool:
    return is_feature_enabled(client, FLAG_DUPLICATE)


def is_precheck_enabled(client: Any) -> bool:
    return is_feature_enabled(client, FLAG_PRECHECK)


def assert_openrouter_assist_allowed(client: Any) -> None:
    """OpenRouter calls share the admin AI assist budget and master flag."""
    assert_admin_ai_enabled(client)