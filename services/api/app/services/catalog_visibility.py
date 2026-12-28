"""Single answer to "may a customer see this entity right now?" for server-side
surfaces that read with the service role (RLS does not apply to them).

Mirrors the public RLS policies (0003 / 0058 / 20260813064106): a listing,
service or event is customer-visible only while its own status is public AND
its owning vendor is ``active``; a canonical product only while ``active``; a
vendor only while ``active``. Used by the ad resolver (a placement whose target
was hidden, blocked or removed never renders) and by admin target validation.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Literal

from app.services.listings.demo import (
    fetch_demo_event_ids,
    fetch_demo_listing_ids,
    fetch_demo_service_ids,
    is_staging_synthetic_slug,
)

TargetKind = Literal["listing", "product", "service", "event", "vendor"]
TARGET_KINDS: tuple[TargetKind, ...] = ("listing", "product", "service", "event", "vendor")

# kind -> (table, public status, owning-vendor column or None, slug column or None)
_SPEC: dict[str, tuple[str, str, str | None, str | None]] = {
    "listing": ("vendor_listings", "active", "vendor_id", None),
    "product": ("products", "active", None, "slug"),
    # Services have no slug column; customer URLs use the service id (same as listing hrefs).
    "service": ("services", "active", "vendor_id", None),
    "event": ("events", "published", "organiser_vendor_id", "slug"),
    "vendor": ("vendors", "active", None, "slug"),
}
_HREF_PREFIX = {
    "listing": "/l/",
    "product": "/p/",
    "service": "/s/",
    "event": "/e/",
    "vendor": "/v/",
}
_LABEL_COLUMN = {
    "listing": "title_override",
    "product": "name",
    "service": "title",
    "event": "title",
    "vendor": "display_name",
}


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [dict(row) for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def active_vendor_ids(client: Any, vendor_ids: Iterable[str]) -> set[str]:
    ids = sorted({str(value) for value in vendor_ids if value})
    if not ids:
        return set()
    rows = _rows(client.table("vendors").select("id, status").in_("id", ids).execute())
    return {str(row["id"]) for row in rows if row.get("status") == "active"}


def _select_columns(kind: str) -> str:
    _table, _status, vendor_column, slug_column = _SPEC[kind]
    columns = ["id", "status", _LABEL_COLUMN[kind]]
    if vendor_column:
        columns.append(vendor_column)
    if slug_column and slug_column not in columns:
        columns.append(slug_column)
    return ", ".join(columns)


def load_targets(client: Any, kind: str, ids: Iterable[str]) -> list[dict[str, Any]]:
    """Rows for ``ids`` with a computed ``visible`` flag, ``label`` and ``href``."""
    table, public_status, vendor_column, slug_column = _SPEC[kind]
    wanted = sorted({str(value) for value in ids if value})
    if not wanted:
        return []
    rows = _rows(client.table(table).select(_select_columns(kind)).in_("id", wanted).execute())
    return _annotate(client, kind, rows)


def search_targets(client: Any, kind: str, query: str, *, limit: int = 20) -> list[dict[str, Any]]:
    table, _status, _vendor, _slug = _SPEC[kind]
    label = _LABEL_COLUMN[kind]
    request = client.table(table).select(_select_columns(kind))
    term = query.strip()
    if term and kind == "listing":
        return _search_listings(client, term, limit=limit)
    if term:
        request = request.ilike(label, f"%{term}%")
    rows = _rows(request.limit(limit).execute())
    return _annotate(client, kind, rows)


def _non_genuine_ids(
    client: Any, kind: str, rows: list[dict[str, Any]], ids: list[str]
) -> set[str]:
    """Ids whose public page is refused for demo or placeholder inventory.

    Only the kinds whose public page applies exactly this rule are covered: listing, service and
    event. A product or shop page also depends on other listings, services and events (and on
    wholesale and vendor status), so those stay answered by status alone rather than guessing.
    """
    if not ids:
        return set()
    if kind == "listing":
        return fetch_demo_listing_ids(client, ids)
    if kind == "service":
        return fetch_demo_service_ids(client, ids)
    if kind == "event":
        # Same two checks as events_public: placeholder photos, or a staging-only slug
        # (is_staging_synthetic_slug is false on the staging plane itself).
        by_media = fetch_demo_event_ids(client, ids)
        by_slug = {str(row["id"]) for row in rows if is_staging_synthetic_slug(row.get("slug"))}
        return by_media | by_slug
    return set()


def _search_listings(client: Any, term: str, *, limit: int) -> list[dict[str, Any]]:
    """Listings by their own title or by their product's name.

    Most listings have no title of their own: buyers see the product's name.
    """
    columns = f"{_select_columns('listing')}, product_id"
    pattern = f"%{term}%"
    products = _rows(
        client.table("products").select("id, name").ilike("name", pattern).limit(100).execute()
    )
    rows = _rows(
        client.table("vendor_listings")
        .select(columns)
        .ilike("title_override", pattern)
        .limit(limit)
        .execute()
    )
    if products and len(rows) < limit:
        found = {str(row["id"]) for row in rows}
        by_product = _rows(
            client.table("vendor_listings")
            .select(columns)
            .in_("product_id", sorted(str(row["id"]) for row in products))
            .limit(limit)
            .execute()
        )
        rows += [row for row in by_product if str(row["id"]) not in found]
    names = {str(row["id"]): row.get("name") for row in products}
    for row in rows:
        row["title_override"] = row.get("title_override") or names.get(str(row.get("product_id")))
    return _annotate(client, "listing", rows[:limit])


def _annotate(client: Any, kind: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _table, public_status, vendor_column, slug_column = _SPEC[kind]
    vendors = (
        active_vendor_ids(client, (str(row.get(vendor_column)) for row in rows))
        if vendor_column
        else set()
    )
    hidden_as_demo = _non_genuine_ids(client, kind, rows, [str(row["id"]) for row in rows])
    out: list[dict[str, Any]] = []
    for row in rows:
        visible = row.get("status") == public_status
        if vendor_column:
            visible = visible and str(row.get(vendor_column)) in vendors
        # The customer pages refuse demo and placeholder-photo inventory with a 404, so it
        # is not "visible to customers" even when its own status is public.
        demo_media = str(row["id"]) in hidden_as_demo
        visible = visible and not demo_media
        key = str(row.get(slug_column) if slug_column else row["id"])
        out.append(
            {
                "kind": kind,
                "id": str(row["id"]),
                "label": str(row.get(_LABEL_COLUMN[kind]) or row["id"]),
                "status": str(row.get("status") or ""),
                "vendor_id": str(row[vendor_column])
                if vendor_column and row.get(vendor_column)
                else None,
                "visible": visible,
                "demo_media": demo_media,
                "href": f"{_HREF_PREFIX[kind]}{key}",
            }
        )
    return out


def visible_target_keys(client: Any, refs: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    """Subset of ``(kind, id)`` refs that customers may currently see."""
    by_kind: dict[str, set[str]] = {}
    for kind, entity_id in refs:
        if kind in _SPEC and entity_id:
            by_kind.setdefault(kind, set()).add(str(entity_id))
    visible: set[tuple[str, str]] = set()
    for kind, ids in by_kind.items():
        for row in load_targets(client, kind, ids):
            if row["visible"]:
                visible.add((kind, row["id"]))
    return visible
