"""Which providers a posted job is for: category and area rules, shared by the broadcast
and the vendor's Jobs page.

Categories. Listings store ``service_categories`` slugs (``home-services``); jobs were once
saved with underscores (``home_services``), so the two never matched. Everything is compared
in the taxonomy form, and queries ask for the old spellings too so older rows still match. A
job also matches listings filed anywhere above or below its category in the tree.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

JOB_CREATED_ACTION = "job.created"
_MAX_DEPTH = 8
# PostgREST puts ``in`` lists in the URL, so long id lists are read in parts.
_ID_CHUNK = 50

# Job categories whose old name is not just the taxonomy slug with underscores.
_RENAMED = {"logistics": "logistics-delivery", "packaging": "packaging-supplies"}

AREA_EXACT = 100.0
AREA_CONTAINS = 50.0
AREA_SHARED_PLACE = 40.0
AREA_UNSTATED = 10.0

_NATIONWIDE = re.compile(
    r"\b(?:nation|country)[- ]?wide\b|\b(?:all|whole|across|anywhere|everywhere)\b.*\bzambia\b"
)
_PLACE_SPLIT = re.compile(r"[,;/&|]|\band\b")
_COUNTRY = "zambia"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def canonical_category(value: str) -> str:
    slug = value.strip().lower().replace("_", "-")
    return _RENAMED.get(slug, slug)


def category_query_values(categories: Iterable[str]) -> list[str]:
    """Every spelling of each category that rows may hold, for a DB filter."""
    old_names = {slug: old for old, slug in _RENAMED.items()}
    values: set[str] = set()
    for category in categories:
        slug = canonical_category(category)
        values.update((slug, slug.replace("-", "_")))
        if slug in old_names:
            values.add(old_names[slug])
    return sorted(values)


@dataclass(frozen=True, slots=True)
class CategoryTree:
    """The service categories: who sits under whom, and what each is called."""

    parents: dict[str, str | None] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)

    def _above(self, slug: str) -> set[str]:
        chain: set[str] = set()
        cursor = self.parents.get(slug)
        while cursor and cursor not in chain and len(chain) < _MAX_DEPTH:
            chain.add(cursor)
            cursor = self.parents.get(cursor)
        return chain

    def related(self, category: str) -> set[str]:
        """The category itself, everything above it and everything below it."""
        slug = canonical_category(category)
        below = {node for node in self.parents if slug in self._above(node)}
        return {slug} | self._above(slug) | below

    def label(self, category: str) -> str:
        """The category's display name."""
        slug = canonical_category(category)
        return self.names.get(slug) or slug.replace("-", " ").capitalize()


def load_category_tree(client: Any) -> CategoryTree:
    """The whole service tree; empty (exact-category matching only) when it can't be read."""
    try:
        found = _rows(
            client.table("service_categories").select("slug, parent_slug, name").execute()
        )
    except Exception:
        return CategoryTree()
    parents: dict[str, str | None] = {}
    names: dict[str, str] = {}
    for row in found:
        if not row.get("slug"):
            continue
        slug = str(row["slug"])
        parents[slug] = str(row["parent_slug"]) if row.get("parent_slug") else None
        name = row.get("name")
        if isinstance(name, str) and name.strip():
            names[slug] = name.strip()
    return CategoryTree(parents=parents, names=names)


def normalize_area(value: str | None) -> str:
    return " ".join(value.strip().lower().split()) if value else ""


def _places(area: str) -> set[str]:
    """The place names in an area. The country says nothing about who is nearby."""
    parts = (part.strip(" .") for part in _PLACE_SPLIT.split(area))
    return {part for part in parts if len(part) >= 3 and part != _COUNTRY}


def _mentions(text: str, place: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(place)}(?!\w)", text) is not None


def area_score(service_area: str | None, requested_area: str | None) -> float:
    """How well a listing's area covers the requested one; 0 means it does not."""
    offered = normalize_area(service_area)
    wanted = normalize_area(requested_area)
    if not wanted:
        return 0.0
    if not offered:
        # The provider set no limit, so they are asked, after everyone who named the area.
        return AREA_UNSTATED
    if offered == wanted:
        return AREA_EXACT
    offered_places, wanted_places = _places(offered), _places(wanted)
    if offered_places and offered_places == wanted_places:
        return AREA_EXACT
    if offered_places & wanted_places:
        covers = offered_places <= wanted_places or wanted_places <= offered_places
        return AREA_CONTAINS if covers else AREA_SHARED_PLACE
    if any(_mentions(offered, place) for place in wanted_places) or any(
        _mentions(wanted, place) for place in offered_places
    ):
        return AREA_SHARED_PLACE
    if offered == _COUNTRY or _NATIONWIDE.search(offered):
        return AREA_UNSTATED
    return 0.0


def load_job_areas(client: Any, job_ids: list[str]) -> dict[str, str]:
    """job id -> area the customer typed (kept on the job's ``job.created`` audit row)."""
    areas: dict[str, str] = {}
    for start in range(0, len(job_ids), _ID_CHUNK):
        found = _rows(
            client.table("audit_log")
            .select("entity_id, after")
            .eq("entity_type", "job")
            .eq("action", JOB_CREATED_ACTION)
            .in_("entity_id", job_ids[start : start + _ID_CHUNK])
            .execute()
        )
        for row in found:
            after = row.get("after")
            area = after.get("service_area") if isinstance(after, dict) else None
            if isinstance(area, str) and area.strip():
                areas.setdefault(str(row.get("entity_id")), area.strip())
    return areas


def load_vendor_services(client: Any, vendor_id: str) -> list[dict[str, Any]]:
    """The vendor's active listings (category and area only)."""
    return _rows(
        client.table("services")
        .select("category, service_area")
        .eq("vendor_id", vendor_id)
        .eq("status", "active")
        .execute()
    )


def services_cover_job(
    services: list[dict[str, Any]],
    tree: CategoryTree,
    *,
    category: str,
    service_area: str,
) -> bool:
    """True when any of the listings is in the job's category branch and covers its area."""
    wanted = tree.related(category)
    return any(
        canonical_category(str(service.get("category") or "")) in wanted
        and area_score(service.get("service_area"), service_area) > 0
        for service in services
    )
