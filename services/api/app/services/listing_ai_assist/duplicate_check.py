"""Catalog duplicate hints: pg_trgm + embedding similarity (admin-only, no merge)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from app.services.admin_category_ai import cost_log
from app.services.admin_category_ai.guard import (
    consume_daily_quota,
    estimate_cost_micros,
    is_admin_ai_enabled,
    raise_if_monthly_killed,
    record_admin_ai_spend,
)
from app.services.listing_ai_assist.flags_guard import is_duplicate_check_enabled
from app.services.listing_ai_assist.review_flags import insert_flag
from app.services.search.embedding_client import (
    fetch_query_embedding,
    format_vector_for_rpc,
    get_embedding_timeout_seconds,
)

logger = logging.getLogger(__name__)

MIN_COMBINED_SCORE = 0.28
DEFAULT_LIMIT = 5
ACTION = "catalog_duplicate_check"


@dataclass(frozen=True)
class DuplicateMatch:
    product_id: str
    name: str
    brand: str | None
    slug: str
    status: str
    trgm_score: float
    vector_score: float
    combined_score: float


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _build_query(name: str, brand: str | None) -> str:
    parts = [name.strip()]
    if brand and brand.strip():
        parts.append(brand.strip())
    return " ".join(parts)


async def _fetch_embedding(query: str) -> tuple[list[float] | None, str | None]:
    if not query.strip():
        return None, None
    timeout = get_embedding_timeout_seconds()
    try:
        embedding = await asyncio.wait_for(fetch_query_embedding(query), timeout=timeout)
    except TimeoutError:
        return None, "embedding_timeout"
    except Exception:
        logger.warning("Catalog duplicate embedding fetch failed", exc_info=True)
        return None, "embedding_error"
    if embedding is None:
        return None, "embedding_unavailable"
    return embedding, None


def _rpc_candidates(
    client: Any,
    *,
    query: str,
    category_id: str,
    embedding: list[float] | None,
    exclude_product_id: str | None,
    limit: int,
) -> list[DuplicateMatch]:
    params: dict[str, Any] = {
        "p_query": query,
        "p_category_id": category_id,
        "p_exclude_product_id": exclude_product_id,
        "p_limit": limit,
    }
    if embedding is not None:
        params["p_embedding"] = format_vector_for_rpc(embedding)
    try:
        response = client.rpc("catalog_duplicate_candidates", params).execute()
    except Exception:
        logger.warning("catalog_duplicate_candidates RPC failed", exc_info=True)
        return []
    out: list[DuplicateMatch] = []
    for row in _rows(response):
        combined = float(row.get("combined_score") or 0)
        if combined < MIN_COMBINED_SCORE:
            continue
        pid = row.get("product_id")
        if not pid:
            continue
        out.append(
            DuplicateMatch(
                product_id=str(pid),
                name=str(row.get("name") or ""),
                brand=str(row["brand"]) if row.get("brand") else None,
                slug=str(row.get("slug") or ""),
                status=str(row.get("status") or ""),
                trgm_score=float(row.get("trgm_score") or 0),
                vector_score=float(row.get("vector_score") or 0),
                combined_score=combined,
            )
        )
    return out


async def find_catalog_duplicates(
    client: Any,
    *,
    name: str,
    brand: str | None,
    category_id: str,
    exclude_product_id: str | None = None,
    limit: int = DEFAULT_LIMIT,
    actor_id: str | None = None,
    vendor_id: str | None = None,
    persist_hints: bool = True,
) -> tuple[list[DuplicateMatch], str | None]:
    """Return top matches; optional admin review rows. Degrades when embedding or AI is off."""
    if not is_duplicate_check_enabled(client):
        return [], None
    query = _build_query(name, brand)
    if len(query) < 2:
        return [], None

    embedding: list[float] | None = None
    degrade_reason: str | None = None
    if is_admin_ai_enabled(client):
        try:
            raise_if_monthly_killed(client, "text")
            consume_daily_quota(client=client, kind="text")
            embedding, degrade_reason = await _fetch_embedding(query)
            if embedding is not None and actor_id:
                micros = estimate_cost_micros(
                    kind="text", units=max(len(query.split()) * 40, 120), model=None, client=client
                )
                record_admin_ai_spend(client=client, micros=micros, kind="text")
                cost_log.write_cost_log(
                    client,
                    actor_id=actor_id,
                    kind="text",
                    action=ACTION,
                    model="embedding",
                    units=len(query),
                    est_cost_usd_micros=micros,
                    outcome="success",
                    detail={"category_id": category_id, "degrade": degrade_reason},
                )
        except Exception as exc:
            from app.errors import AppError

            if isinstance(exc, AppError):
                degrade_reason = str(exc.code or "ai_cap")
            else:
                logger.warning("Duplicate-check embedding skipped", exc_info=True)
                degrade_reason = degrade_reason or "embedding_skipped"
            embedding = None

    matches = _rpc_candidates(
        client,
        query=query,
        category_id=category_id,
        embedding=embedding,
        exclude_product_id=exclude_product_id,
        limit=limit,
    )

    if persist_hints and matches:
        top = matches[0]
        insert_flag(
            client,
            flag_kind="duplicate_hint",
            summary=f"Possible duplicate of {top.name}",
            detail={
                "proposed_name": name,
                "proposed_brand": brand,
                "matches": [
                    {
                        "product_id": m.product_id,
                        "name": m.name,
                        "brand": m.brand,
                        "slug": m.slug,
                        "status": m.status,
                        "trgm_score": m.trgm_score,
                        "vector_score": m.vector_score,
                        "combined_score": m.combined_score,
                    }
                    for m in matches
                ],
            },
            vendor_id=vendor_id,
            product_id=exclude_product_id,
        )

    return matches, degrade_reason