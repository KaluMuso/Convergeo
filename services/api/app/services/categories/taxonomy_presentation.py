"""Presentation rows for service and event taxonomy nodes (slug primary keys)."""

from __future__ import annotations

import logging
from typing import Any, Literal

from app.errors import AppError
from app.services.categories import taxonomy as tx
from app.services.categories.presentation import (
    PRESENTATIONS_CACHE_KEY,
    CategoryPresentationOut,
    CategoryPresentationUpsert,
    _is_missing_table,
    _rows,
    invalidate_public_presentations_cache,
    row_to_presentation,
)

logger = logging.getLogger(__name__)

TABLE = "taxonomy_presentations"
PRESENTATION_COLUMNS = (
    "umbrella, node_id, icon_public_id, banner_public_id, "
    "banner_title_i18n, banner_description_i18n, updated_at"
)
TaxonomyPresentationUmbrella = Literal["service", "event"]


def _load_taxonomy_row(client: Any, umbrella: TaxonomyPresentationUmbrella, node_id: str) -> None:
    tx.get_node(client, umbrella, node_id)


def load_taxonomy_presentations(
    client: Any,
    umbrella: TaxonomyPresentationUmbrella,
    *,
    public_only: bool,
) -> list[CategoryPresentationOut]:
    try:
        rows = _rows(
            client.table(TABLE)
            .select(PRESENTATION_COLUMNS)
            .eq("umbrella", umbrella)
            .execute()
        )
    except Exception as exc:
        if _is_missing_table(exc):
            logger.warning("taxonomy_presentations table missing; migration not applied yet")
            return []
        raise
    if not rows:
        return []
    nodes = {n.id: n for n in tx.list_admin_nodes(client, umbrella)}
    result: list[CategoryPresentationOut] = []
    for row in rows:
        node_id = str(row.get("node_id"))
        node = nodes.get(node_id)
        if node is None:
            continue
        if public_only and (node.status != "published" or not node.show_in_customer):
            continue
        payload = {**row, "category_id": node_id}
        result.append(row_to_presentation(payload, node.slug))
    result.sort(key=lambda item: item.slug)
    return result


def upsert_taxonomy_presentation(
    client: Any,
    umbrella: TaxonomyPresentationUmbrella,
    node_id: str,
    body: CategoryPresentationUpsert,
    *,
    actor: str,
) -> CategoryPresentationOut:
    if body.is_empty():
        raise AppError(
            code="validation_error",
            message="Set an icon, a banner or banner text, or delete the presentation",
            http_status=422,
        )
    node = tx.get_node(client, umbrella, node_id)
    payload = {
        "umbrella": umbrella,
        "node_id": node_id,
        "icon_public_id": body.icon_public_id,
        "banner_public_id": body.banner_public_id,
        "banner_title_i18n": body.banner_title_i18n,
        "banner_description_i18n": body.banner_description_i18n,
        "updated_by": actor,
    }
    rows = _rows(
        client.table(TABLE).upsert(payload, on_conflict="umbrella,node_id").execute()
    )
    after = rows[0] if rows else None
    if after is None:
        rows = _rows(
            client.table(TABLE)
            .select(PRESENTATION_COLUMNS)
            .eq("umbrella", umbrella)
            .eq("node_id", node_id)
            .limit(1)
            .execute()
        )
        after = rows[0] if rows else None
    if after is None:
        raise AppError(
            code="internal_error",
            message="taxonomy presentation write returned no row",
            http_status=500,
        )
    invalidate_public_presentations_cache()
    return row_to_presentation({**after, "category_id": node_id}, node.slug)


def delete_taxonomy_presentation(
    client: Any,
    umbrella: TaxonomyPresentationUmbrella,
    node_id: str,
) -> dict[str, Any] | None:
    _load_taxonomy_row(client, umbrella, node_id)
    rows = _rows(
        client.table(TABLE)
        .select(PRESENTATION_COLUMNS)
        .eq("umbrella", umbrella)
        .eq("node_id", node_id)
        .limit(1)
        .execute()
    )
    before = rows[0] if rows else None
    if before is None:
        raise AppError(
            code="not_found",
            message="taxonomy presentation not found",
            http_status=404,
            details={"umbrella": umbrella, "node_id": node_id},
        )
    client.table(TABLE).delete().eq("umbrella", umbrella).eq("node_id", node_id).execute()
    invalidate_public_presentations_cache()
    return before