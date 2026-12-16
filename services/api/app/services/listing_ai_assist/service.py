"""Run one listing-assist suggestion: guard, call, sanitise, log, store."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Literal

from app.errors import AppError
from app.services.admin_category_ai import clients, cost_log
from app.services.admin_category_ai.guard import (
    MICROS_PER_USD,
    assert_admin_ai_enabled,
    consume_daily_quota,
    consume_vendor_text_quota,
    estimate_cost_micros,
    raise_if_monthly_killed,
    record_admin_ai_spend,
)
from app.services.listing_ai_assist import prompts

Role = Literal["admin", "vendor"]
TABLE = "ai_assist_suggestions"
#: Flat estimate added to a web-lookup call (search plugin fee). Reconcile monthly.
WEB_LOOKUP_FLAT_USD = Decimal("0.03")
DEFAULT_WEB_MODEL = "openai/gpt-4o-mini:online"
ACTION = "listing_assist"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    return [data] if isinstance(data, dict) else []


def _fail(code: str, key: str, status: int = 502) -> AppError:
    return AppError(code=code, message=key, http_status=status, details={"i18n_key": key})


async def run_suggestion(
    client: Any,
    *,
    role: Role,
    actor_id: str,
    vendor_id: str | None,
    kind: str,
    name: str,
    brand: str | None,
    category_name: str | None,
    web_lookup: bool,
) -> dict[str, Any]:
    """Return the sanitised proposal plus its stored suggestion id.

    Nothing here touches a listing: the caller shows the proposal for review.
    """
    if web_lookup and role != "admin":
        raise AppError(
            code="ai_assist.web_lookup_admin_only",
            message="aiAssist.webLookupAdminOnly",
            http_status=403,
            details={"i18n_key": "aiAssist.webLookupAdminOnly"},
        )
    assert_admin_ai_enabled(client)
    raise_if_monthly_killed(client, "text")
    if role == "vendor":
        if not vendor_id:
            raise AppError(code="forbidden", message="Vendor required", http_status=403)
        consume_vendor_text_quota(client=client, vendor_id=vendor_id)
    else:
        consume_daily_quota(client=client, kind="text")

    user_prompt = prompts.build_user_prompt(
        kind=kind, name=name, brand=brand, category_name=category_name, web_lookup=web_lookup
    )
    model_override = os.environ.get("ADMIN_AI_WEB_MODEL", DEFAULT_WEB_MODEL) if web_lookup else None
    try:
        parsed, model, tokens, sources = await clients.call_openrouter_chat(
            system=prompts.SYSTEM_PROMPT,
            user=user_prompt,
            max_tokens=900,
            model=model_override,
        )
        micros = estimate_cost_micros(kind="text", units=tokens, model=model, client=client)
        if web_lookup:
            micros += int(WEB_LOOKUP_FLAT_USD * MICROS_PER_USD)
        record_admin_ai_spend(client=client, micros=micros, kind="text")
        cost_log.write_cost_log(
            client,
            actor_id=actor_id,
            kind="text",
            action=ACTION,
            model=model,
            units=tokens,
            est_cost_usd_micros=micros,
            outcome="success",
            detail={"role": role, "kind": kind, "web_lookup": web_lookup},
        )
    except Exception as exc:
        if isinstance(exc, clients.OpenRouterBadReply) and exc.tokens > 0:
            # The provider charged for a reply we could not use: still count the spend.
            record_admin_ai_spend(
                client=client,
                micros=estimate_cost_micros(
                    kind="text", units=exc.tokens, model=exc.model, client=client
                ),
                kind="text",
            )
        cost_log.write_cost_log(
            client,
            actor_id=actor_id,
            kind="text",
            action=ACTION,
            model=None,
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"role": role, "kind": kind, "error": str(exc)[:300]},
        )
        raise _fail("ai_assist.failed", "aiAssist.failed") from exc

    output = prompts.sanitize_output(parsed)
    kept_sources = (
        [
            {**s, "title": "" if prompts.has_price(s.get("title", "")) else s.get("title", "")}
            for s in sources
        ]
        if web_lookup
        else []
    )
    if web_lookup and not kept_sources:
        # Spend is already recorded; a lookup without sources is not stored or shown.
        raise _fail("ai_assist.no_sources", "aiAssist.noSources", 422)
    inserted = _rows(
        client.table(TABLE)
        .insert(
            {
                "actor_id": actor_id,
                "actor_role": role,
                "vendor_id": vendor_id,
                "subject_kind": kind,
                "subject_name": name,
                "web_lookup": web_lookup,
                "output": output,
                "sources": kept_sources,
            }
        )
        .execute()
    )
    suggestion_id = str(inserted[0]["id"]) if inserted and inserted[0].get("id") else None
    return {**output, "sources": kept_sources, "suggestion_id": suggestion_id}


def record_decision(
    client: Any, *, suggestion_id: str, actor_id: str, decision: Literal["accepted", "rejected"]
) -> None:
    """Audit the human review. Only the actor who requested it may decide, once."""
    rows = _rows(
        client.table(TABLE)
        .select("id,actor_id,status")
        .eq("id", suggestion_id)
        .maybe_single()
        .execute()
    )
    row = rows[0] if rows else None
    if row is None or str(row.get("actor_id")) != actor_id:
        raise AppError(code="not_found", message="Suggestion not found", http_status=404)
    if row.get("status") != "proposed":
        raise AppError(
            code="ai_assist.already_decided",
            message="aiAssist.alreadyDecided",
            http_status=409,
            details={"i18n_key": "aiAssist.alreadyDecided"},
        )
    from datetime import UTC, datetime

    client.table(TABLE).update(
        {"status": decision, "decided_at": datetime.now(UTC).isoformat()}
    ).eq("id", suggestion_id).eq("status", "proposed").execute()
