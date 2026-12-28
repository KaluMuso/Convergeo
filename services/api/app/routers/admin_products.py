from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, Protocol
from uuid import UUID

from app.core.admin_audit import AdminAuditRecorder, get_admin_audit_recorder
from app.core.auth import CurrentUser, require_moderator, require_role
from app.deps import get_supabase_client
from app.errors import AppError
from app.routers.admin_base import router as admin_router
from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.vendor_plans.canonical_photos import seed_canonical_images_from_listings
from app.services.vendor_plans.resolver import shared_photos_enabled
from app.settings import get_settings
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)

DUPLICATE_SIMILARITY_THRESHOLD = 0.3
MAX_DUPLICATE_PAIRS = 100
MAX_RELATED_PRODUCTS = 12

PRODUCT_STATUSES = frozenset({"pending_moderation", "active", "merged"})
MERGEABLE_STATUSES = frozenset({"pending_moderation", "active"})

products_router = APIRouter(prefix="/products", tags=["admin-products"])
canonical_router = APIRouter(prefix="/products/canonical", tags=["admin-canonical-products"])


class ServiceRoleClient(Protocol):
    @property
    def client(self) -> Any: ...


class ProductSummary(BaseModel):
    id: UUID
    name: str
    slug: str
    brand: str | None = None
    category_id: UUID
    category_name: str | None = None
    status: str
    aliases: list[str] = Field(default_factory=list)


class DuplicatePairOut(BaseModel):
    product_a: ProductSummary
    product_b: ProductSummary
    similarity: float


class MergeProductsRequest(BaseModel):
    survivor_id: UUID
    loser_id: UUID


class MergeProductsResponse(BaseModel):
    survivor_id: UUID
    loser_id: UUID
    listings_repointed: int
    merged_aliases: list[str]
    slug_redirect_from: str
    slug_redirect_to: str
    idempotent: bool


class ProductRelationItem(BaseModel):
    related_product_id: UUID
    name: str
    slug: str
    position: int


class ProductRelationsResponse(BaseModel):
    product_id: UUID
    related: list[ProductRelationItem] = Field(default_factory=list)


class SetProductRelationsRequest(BaseModel):
    related_product_ids: list[UUID] = Field(default_factory=list, max_length=MAX_RELATED_PRODUCTS)


class ProductMergeError(AppError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "product_merge_invalid",
        http_status: int = 409,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, http_status=http_status, details=details)


def _table(client: ServiceRoleClient, name: str) -> Any:
    return client.client.table(name)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _normalize_trgm_text(text: str) -> str:
    return " ".join(text.lower().split())


def _trigrams(text: str) -> set[str]:
    padded = f"  {_normalize_trgm_text(text)} "
    if len(padded) < 3:
        return set()
    return {padded[index : index + 3] for index in range(len(padded) - 2)}


def pg_trgm_similarity(left: str, right: str) -> float:
    """Mirror PostgreSQL pg_trgm `similarity(text, text)` for title matching."""
    if left == right:
        return 1.0
    left_trigrams = _trigrams(left)
    right_trigrams = _trigrams(right)
    if not left_trigrams or not right_trigrams:
        return 0.0
    shared = len(left_trigrams & right_trigrams)
    return shared / max(len(left_trigrams), len(right_trigrams))


def _serialize_product(
    row: dict[str, Any],
    *,
    category_names: dict[str, str] | None = None,
) -> ProductSummary:
    aliases_raw = row.get("aliases")
    aliases = [str(alias) for alias in aliases_raw] if isinstance(aliases_raw, list) else []
    brand = row.get("brand")
    category_id = UUID(str(row["category_id"]))
    category_name = None
    if category_names:
        category_name = category_names.get(str(category_id))
    return ProductSummary(
        id=UUID(str(row["id"])),
        name=str(row["name"]),
        slug=str(row["slug"]),
        brand=str(brand) if isinstance(brand, str) else None,
        category_id=category_id,
        category_name=category_name,
        status=str(row["status"]),
        aliases=aliases,
    )


def _load_product(client: ServiceRoleClient, product_id: str) -> dict[str, Any]:
    response = (
        _table(client, "products")
        .select("id, name, slug, brand, description, category_id, status, aliases, merged_into_id")
        .eq("id", product_id)
        .maybe_single()
        .execute()
    )
    row = _single_row(response)
    if row is None:
        raise AppError(code="not_found", message="Product not found", http_status=404)
    return row


def _load_product_relations(
    client: ServiceRoleClient, product_id: str
) -> list[ProductRelationItem]:
    """Return the curated related products for `product_id`, ordered by position."""
    relations = (
        _table(client, "product_relations")
        .select("related_product_id, position")
        .eq("product_id", product_id)
        .order("position")
        .execute()
    )
    rows = _rows(relations)
    related_ids = [str(row["related_product_id"]) for row in rows if row.get("related_product_id")]
    if not related_ids:
        return []

    products_response = (
        _table(client, "products").select("id, name, slug").in_("id", related_ids).execute()
    )
    product_by_id = {str(row["id"]): row for row in _rows(products_response)}

    items: list[ProductRelationItem] = []
    for row in rows:
        related_id = str(row["related_product_id"])
        product = product_by_id.get(related_id)
        if product is None:
            continue
        items.append(
            ProductRelationItem(
                related_product_id=UUID(related_id),
                name=str(product["name"]),
                slug=str(product["slug"]),
                position=int(row.get("position") or 0),
            )
        )
    return items


def _pair_key(left_id: str, right_id: str) -> tuple[str, str]:
    return (left_id, right_id) if left_id <= right_id else (right_id, left_id)


def find_duplicate_pairs(
    client: ServiceRoleClient,
    *,
    threshold: float = DUPLICATE_SIMILARITY_THRESHOLD,
    limit: int = MAX_DUPLICATE_PAIRS,
) -> list[DuplicatePairOut]:
    response = (
        _table(client, "products")
        .select("id, name, slug, brand, category_id, status, aliases, merged_into_id")
        .neq("status", "merged")
        .execute()
    )
    candidates = _rows(response)
    by_category: dict[str, list[dict[str, Any]]] = {}
    for row in candidates:
        category_id = str(row.get("category_id") or "")
        if not category_id:
            continue
        by_category.setdefault(category_id, []).append(row)

    category_ids = sorted(by_category.keys())
    category_names: dict[str, str] = {}
    if category_ids:
        names_response = (
            _table(client, "categories").select("id, name").in_("id", category_ids).execute()
        )
        for row in _rows(names_response):
            category_names[str(row["id"])] = str(row.get("name") or "")

    pairs: list[DuplicatePairOut] = []
    seen: set[tuple[str, str]] = set()
    for category_rows in by_category.values():
        for index, left in enumerate(category_rows):
            left_id = str(left["id"])
            left_name = str(left.get("name") or "")
            for right in category_rows[index + 1 :]:
                right_id = str(right["id"])
                key = _pair_key(left_id, right_id)
                if key in seen:
                    continue
                similarity = pg_trgm_similarity(left_name, str(right.get("name") or ""))
                if similarity < threshold:
                    continue
                seen.add(key)
                pairs.append(
                    DuplicatePairOut(
                        product_a=_serialize_product(left, category_names=category_names),
                        product_b=_serialize_product(right, category_names=category_names),
                        similarity=round(similarity, 4),
                    )
                )

    pairs.sort(key=lambda pair: pair.similarity, reverse=True)
    return pairs[:limit]


def _union_aliases(
    survivor_aliases: list[str],
    loser_aliases: list[str],
    *,
    loser_slug: str,
    survivor_slug: str,
) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for value in [*survivor_aliases, *loser_aliases, loser_slug]:
        normalized = value.strip()
        if not normalized or normalized == survivor_slug or normalized in seen:
            continue
        seen.add(normalized)
        merged.append(normalized)
    return merged


def _guard_product_merge_transition(
    *,
    loser: dict[str, Any],
    survivor_id: str,
) -> bool:
    """Return True when merge is an idempotent no-op (loser already merged into survivor)."""
    status = str(loser.get("status") or "")
    merged_into_id = loser.get("merged_into_id")
    if status == "merged":
        if merged_into_id and str(merged_into_id) == survivor_id:
            return True
        raise ProductMergeError(
            "Loser product is already merged into a different canonical product",
            code="product_already_merged",
            http_status=409,
            details={
                "loser_id": str(loser["id"]),
                "merged_into_id": str(merged_into_id) if merged_into_id else None,
            },
        )
    if status not in MERGEABLE_STATUSES:
        raise ProductMergeError(
            f"Cannot merge product with status {status}",
            code="product_invalid_status",
            http_status=409,
            details={"status": status},
        )
    return False


def transition_product_merge(
    *,
    actor_id: str,  # noqa: ARG001 — reserved for future actor-scoped audit enrichment
    survivor_id: str,
    loser_id: str,
    service_client: ServiceRoleClient,
) -> tuple[dict[str, Any], bool]:
    if survivor_id == loser_id:
        raise ProductMergeError(
            "Cannot merge a product into itself",
            code="product_self_merge",
            http_status=400,
        )

    survivor = _load_product(service_client, survivor_id)
    loser = _load_product(service_client, loser_id)

    if str(survivor["category_id"]) != str(loser["category_id"]):
        raise ProductMergeError(
            "Cannot merge products across categories",
            code="product_cross_category_merge",
            http_status=409,
            details={
                "survivor_category_id": str(survivor["category_id"]),
                "loser_category_id": str(loser["category_id"]),
            },
        )

    idempotent = _guard_product_merge_transition(loser=loser, survivor_id=survivor_id)
    survivor_status = str(survivor.get("status") or "")
    if not idempotent and survivor_status != "active":
        # Listings move onto the survivor. A survivor that is not approved (or already merged
        # away) is hidden from shoppers, so the merge would take live listings off sale.
        raise ProductMergeError(
            "Merge into an approved product only",
            code="product_survivor_not_active",
            http_status=409,
            details={"status": survivor_status},
        )
    before = {
        "survivor": {
            "id": survivor["id"],
            "slug": survivor["slug"],
            "aliases": survivor.get("aliases") or [],
            "status": survivor["status"],
        },
        "loser": {
            "id": loser["id"],
            "slug": loser["slug"],
            "aliases": loser.get("aliases") or [],
            "status": loser["status"],
            "merged_into_id": loser.get("merged_into_id"),
        },
    }

    if idempotent:
        after = dict(before)
        return {
            "survivor_id": survivor_id,
            "loser_id": loser_id,
            "listings_repointed": 0,
            "merged_aliases": [
                str(alias) for alias in (survivor.get("aliases") or []) if isinstance(alias, str)
            ],
            "slug_redirect_from": str(loser["slug"]),
            "slug_redirect_to": str(survivor["slug"]),
            "before": before,
            "after": after,
        }, True

    listings_response = (
        _table(service_client, "vendor_listings").select("id").eq("product_id", loser_id).execute()
    )
    listing_rows = _rows(listings_response)
    listings_repointed = 0
    if listing_rows:
        update_response = (
            _table(service_client, "vendor_listings")
            .update({"product_id": survivor_id})
            .eq("product_id", loser_id)
            .execute()
        )
        listings_repointed = len(_rows(update_response))

    survivor_aliases = [
        str(alias) for alias in (survivor.get("aliases") or []) if isinstance(alias, str)
    ]
    loser_aliases = [str(alias) for alias in (loser.get("aliases") or []) if isinstance(alias, str)]
    merged_aliases = _union_aliases(
        survivor_aliases,
        loser_aliases,
        loser_slug=str(loser["slug"]),
        survivor_slug=str(survivor["slug"]),
    )

    loser_transition = (
        _table(service_client, "products")
        .update(
            {
                "status": "merged",
                "merged_into_id": survivor_id,
            }
        )
        .eq("id", loser_id)
        .in_("status", list(MERGEABLE_STATUSES))
        .execute()
    )
    if not _rows(loser_transition):
        refreshed_loser = _load_product(service_client, loser_id)
        if _guard_product_merge_transition(loser=refreshed_loser, survivor_id=survivor_id):
            after = dict(before)
            return {
                "survivor_id": survivor_id,
                "loser_id": loser_id,
                "listings_repointed": 0,
                "merged_aliases": merged_aliases,
                "slug_redirect_from": str(loser["slug"]),
                "slug_redirect_to": str(survivor["slug"]),
                "before": before,
                "after": after,
            }, True
        raise ProductMergeError(
            "Failed to transition loser product to merged status",
            code="product_merge_transition_failed",
            http_status=409,
        )

    touch_timestamp = datetime.now(UTC).isoformat()
    survivor_update = (
        _table(service_client, "products")
        .update(
            {
                "aliases": merged_aliases,
                "updated_at": touch_timestamp,
            }
        )
        .eq("id", survivor_id)
        .execute()
    )
    if not _rows(survivor_update):
        raise AppError(
            code="product_merge_failed",
            message="Failed to update survivor product aliases",
            http_status=500,
        )

    merged_after: dict[str, Any] = {
        "survivor": {
            "id": survivor["id"],
            "slug": survivor["slug"],
            "aliases": merged_aliases,
            "status": survivor["status"],
            "updated_at": touch_timestamp,
        },
        "loser": {
            "id": loser["id"],
            "slug": loser["slug"],
            "aliases": loser_aliases,
            "status": "merged",
            "merged_into_id": survivor_id,
        },
        "listings_repointed": listings_repointed,
    }

    return {
        "survivor_id": survivor_id,
        "loser_id": loser_id,
        "listings_repointed": listings_repointed,
        "merged_aliases": merged_aliases,
        "slug_redirect_from": str(loser["slug"]),
        "slug_redirect_to": str(survivor["slug"]),
        "before": before,
        "after": merged_after,
    }, False


@products_router.get("/duplicates", response_model=list[DuplicatePairOut])
def list_duplicate_products(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> list[DuplicatePairOut]:
    return find_duplicate_pairs(service_client)


@products_router.post("/merge", response_model=MergeProductsResponse)
def merge_products(
    body: MergeProductsRequest,
    current_user: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> MergeProductsResponse:
    survivor_id = str(body.survivor_id)
    loser_id = str(body.loser_id)
    result, idempotent = transition_product_merge(
        actor_id=current_user.id,
        survivor_id=survivor_id,
        loser_id=loser_id,
        service_client=service_client,
    )

    recorder.record(
        action="admin.products.merge",
        entity_type="product",
        entity_id=survivor_id,
        before=result["before"],
        after=result["after"],
    )

    return MergeProductsResponse(
        survivor_id=UUID(survivor_id),
        loser_id=UUID(loser_id),
        listings_repointed=int(result["listings_repointed"]),
        merged_aliases=list(result["merged_aliases"]),
        slug_redirect_from=str(result["slug_redirect_from"]),
        slug_redirect_to=str(result["slug_redirect_to"]),
        idempotent=idempotent,
    )


@products_router.get("/search", response_model=list[ProductSummary])
def search_products(
    q: Annotated[str, Query(min_length=1, max_length=120)],
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[ProductSummary]:
    """Admin type-ahead over the catalog, for picking curation anchors/targets."""
    # Strip PostgREST or_/ilike metacharacters so the query can't break out of the
    # filter expression (defense-in-depth even though the route is admin-only).
    pattern = "".join(char for char in q if char not in ",()%*:").strip()
    if not pattern:
        return []
    response = (
        _table(service_client, "products")
        .select("id, name, slug, brand, category_id, status, aliases")
        .neq("status", "merged")
        .or_(f"name.ilike.%{pattern}%,slug.ilike.%{pattern}%")
        .order("name")
        .limit(limit)
        .execute()
    )
    return [_serialize_product(row) for row in _rows(response)]


@products_router.get("/{product_id}/relations", response_model=ProductRelationsResponse)
def get_product_relations(
    product_id: UUID,
    _admin: Annotated[CurrentUser, Depends(require_role("admin"))],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
) -> ProductRelationsResponse:
    product = _load_product(service_client, str(product_id))
    return ProductRelationsResponse(
        product_id=UUID(str(product["id"])),
        related=_load_product_relations(service_client, str(product_id)),
    )


@products_router.put("/{product_id}/relations", response_model=ProductRelationsResponse)
def set_product_relations(
    product_id: UUID,
    body: SetProductRelationsRequest,
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> ProductRelationsResponse:
    product_id_str = str(product_id)
    _load_product(service_client, product_id_str)  # 404 when the anchor product is gone

    # Dedup while preserving the caller's ordering; a product cannot relate to itself.
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for related_id in body.related_product_ids:
        related_id_str = str(related_id)
        if related_id_str == product_id_str:
            raise AppError(
                code="product_relation_self",
                message="A product cannot be related to itself",
                http_status=400,
            )
        if related_id_str in seen:
            continue
        seen.add(related_id_str)
        ordered_ids.append(related_id_str)

    # Every related product must exist and be active/shoppable.
    if ordered_ids:
        related_response = (
            _table(service_client, "products").select("id, status").in_("id", ordered_ids).execute()
        )
        active_ids = {
            str(row["id"]) for row in _rows(related_response) if str(row.get("status")) == "active"
        }
        invalid = [related_id for related_id in ordered_ids if related_id not in active_ids]
        if invalid:
            raise AppError(
                code="product_relation_invalid",
                message="Related products must exist and be active",
                http_status=422,
                details={"invalid_ids": invalid},
            )

    before = {
        "related": [
            item.model_dump(mode="json")
            for item in _load_product_relations(service_client, product_id_str)
        ]
    }

    # Replace-all: clear the existing curation, then re-insert in the requested order.
    _table(service_client, "product_relations").delete().eq("product_id", product_id_str).execute()
    if ordered_ids:
        rows = [
            {
                "product_id": product_id_str,
                "related_product_id": related_id,
                "position": index,
            }
            for index, related_id in enumerate(ordered_ids)
        ]
        _table(service_client, "product_relations").insert(rows).execute()

    related_items = _load_product_relations(service_client, product_id_str)
    after = {"related": [item.model_dump(mode="json") for item in related_items]}

    recorder.record(
        action="admin.products.set_relations",
        entity_type="product",
        entity_id=product_id_str,
        before=before,
        after=after,
    )

    return ProductRelationsResponse(product_id=product_id, related=related_items)


class CanonicalQueueItem(BaseModel):
    description: str | None = None
    spec: dict[str, Any] = Field(default_factory=dict)
    id: UUID
    name: str
    slug: str
    brand: str | None = None
    category_id: UUID
    category_name: str | None = None
    status: str
    vendor_id: UUID | None = None
    vendor_display_name: str | None = None
    listing_id: UUID | None = None
    image_urls: list[str] = Field(default_factory=list)
    price_ngwee: int | None = None
    updated_at: datetime


class CanonicalStatusPatch(BaseModel):
    status: Literal["active", "rejected"]
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_reason_on_reject(self) -> CanonicalStatusPatch:
        if self.status == "rejected" and not (self.reason and self.reason.strip()):
            raise ValueError("reason is required when status is rejected")
        return self


class CanonicalStatusResponse(BaseModel):
    product_id: UUID
    status: str
    listings_updated: int
    idempotent: bool = False


def _cloudinary_delivery_url(public_id: str) -> str | None:
    try:
        settings = get_settings()
        cloud_name = settings.cloudinary_cloud_name
    except ValueError:
        return None
    normalized = public_id.strip().lstrip("/")
    if not normalized:
        return None
    return f"https://res.cloudinary.com/{cloud_name}/image/upload/f_auto,q_auto/{normalized}"


def _load_canonical_images(
    service_client: ServiceRoleClient,
    product_id: str,
) -> list[str]:
    listings_response = (
        _table(service_client, "vendor_listings")
        .select("id")
        .eq("product_id", product_id)
        .execute()
    )
    listing_ids = [str(row["id"]) for row in _rows(listings_response) if row.get("id") is not None]
    if not listing_ids:
        return []

    images_response = (
        _table(service_client, "listing_images")
        .select("cloudinary_public_id, position")
        .in_("listing_id", listing_ids)
        .order("position")
        .execute()
    )
    urls: list[str] = []
    for row in _rows(images_response):
        public_id = row.get("cloudinary_public_id")
        if not isinstance(public_id, str) or not public_id.strip():
            continue
        url = _cloudinary_delivery_url(public_id)
        if url:
            urls.append(url)
    return urls


def _load_submitter_context(
    service_client: ServiceRoleClient,
    product_id: str,
) -> tuple[UUID | None, str | None, UUID | None, int | None]:
    response = (
        _table(service_client, "vendor_listings")
        .select("id, vendor_id, price_ngwee, vendors(display_name)")
        .eq("product_id", product_id)
        .order("created_at", desc=False)
        .limit(1)
        .execute()
    )
    rows = _rows(response)
    if not rows:
        return None, None, None, None
    row = rows[0]
    vendor_id = row.get("vendor_id")
    listing_id = row.get("id")
    vendor_name: str | None = None
    vendors = row.get("vendors")
    if isinstance(vendors, dict):
        name = vendors.get("display_name")
        vendor_name = str(name) if isinstance(name, str) else None
    price_raw = row.get("price_ngwee")
    price_ngwee = int(price_raw) if isinstance(price_raw, int) else None
    return (
        UUID(str(vendor_id)) if vendor_id else None,
        vendor_name,
        UUID(str(listing_id)) if listing_id else None,
        price_ngwee,
    )


def _activate_draft_listings(service_client: Any, product_id: str) -> int:
    """Publish the product's draft listings; a shop at its plan's active-listing
    limit keeps its listing as a draft instead of failing the whole approval."""
    try:
        response = (
            _table(service_client, "vendor_listings")
            .update({"status": "active"})
            .eq("product_id", product_id)
            .eq("status", "draft")
            .execute()
        )
        return len(_rows(response))
    except Exception as exc:
        if not (
            getattr(exc, "code", None) == "PT403"
            and getattr(exc, "message", None) == "listing_plan_limit_reached"
        ):
            raise
    drafts = _rows(
        _table(service_client, "vendor_listings")
        .select("id")
        .eq("product_id", product_id)
        .eq("status", "draft")
        .execute()
    )
    activated = 0
    for row in drafts:
        try:
            result = (
                _table(service_client, "vendor_listings")
                .update({"status": "active"})
                .eq("id", str(row["id"]))
                .eq("status", "draft")
                .execute()
            )
        except Exception as exc:
            if getattr(exc, "message", None) == "listing_plan_limit_reached":
                continue
            raise
        activated += len(_rows(result))
    return activated


def transition_canonical_moderation(
    *,
    product_id: str,
    target_status: Literal["active", "rejected"],
    reason: str | None,
    service_client: ServiceRoleClient,
) -> tuple[dict[str, Any], bool]:
    product = _load_product(service_client, product_id)
    current_status = str(product.get("status") or "")
    if current_status == "merged":
        raise AppError(
            code="product_invalid_status",
            message="Merged canonical products cannot be moderated",
            http_status=409,
            details={"status": current_status},
        )
    if target_status == "active" and current_status == "active":
        return {"product_id": product_id, "status": "active", "listings_updated": 0}, True
    if target_status == "rejected" and current_status != "pending_moderation":
        raise AppError(
            code="product_invalid_status",
            message="Only pending_moderation products can be rejected",
            http_status=409,
            details={"status": current_status},
        )
    if target_status == "active" and current_status != "pending_moderation":
        raise AppError(
            code="product_invalid_status",
            message="Only pending_moderation products can be approved",
            http_status=409,
            details={"status": current_status},
        )

    listings_updated = 0
    if target_status == "active":
        product_update = (
            _table(service_client, "products")
            .update({"status": "active"})
            .eq("id", product_id)
            .eq("status", "pending_moderation")
            .execute()
        )
        if not _rows(product_update):
            refreshed = _load_product(service_client, product_id)
            if str(refreshed.get("status")) == "active":
                return {"product_id": product_id, "status": "active", "listings_updated": 0}, True
            raise AppError(
                code="product_moderation_failed",
                message="Failed to approve canonical product",
                http_status=409,
            )
        listings_updated = _activate_draft_listings(service_client, product_id)
        return {
            "product_id": product_id,
            "status": "active",
            "listings_updated": listings_updated,
        }, False

    # reject: remove draft listings, delete pending canonical
    shops_response = (
        _table(service_client, "vendor_listings")
        .select("vendor_id")
        .eq("product_id", product_id)
        .in_("status", ["draft", "active", "paused"])
        .execute()
    )
    shop_ids = sorted(
        {str(row["vendor_id"]) for row in _rows(shops_response) if row.get("vendor_id")}
    )
    if not shop_ids:
        # A first try may have removed the listings and then failed before the product was
        # deleted. On the repeat those shops are still owed their message (sending it again
        # is harmless: the outbox keeps one row per product and shop).
        earlier = (
            _table(service_client, "vendor_listings")
            .select("vendor_id")
            .eq("product_id", product_id)
            .eq("status", "removed")
            .execute()
        )
        shop_ids = sorted({str(row["vendor_id"]) for row in _rows(earlier) if row.get("vendor_id")})
    listings_response = (
        _table(service_client, "vendor_listings")
        .update({"status": "removed"})
        .eq("product_id", product_id)
        .in_("status", ["draft", "active", "paused"])
        .execute()
    )
    listings_updated = len(_rows(listings_response))
    delete_response = (
        _table(service_client, "products")
        .delete()
        .eq("id", product_id)
        .eq("status", "pending_moderation")
        .execute()
    )
    if not _rows(delete_response):
        raise AppError(
            code="product_moderation_failed",
            message="Failed to reject canonical product",
            http_status=409,
        )
    return {
        "product_id": product_id,
        "status": "rejected",
        "listings_updated": listings_updated,
        "reason": reason.strip() if reason else None,
        "vendor_ids": shop_ids,
        "product_name": str(product.get("name") or ""),
    }, False


def _category_names(service_client: ServiceRoleClient, ids: set[str]) -> dict[str, str]:
    """Names for the categories a pending product asks to sit in (empty on any failure)."""
    if not ids:
        return {}
    try:
        response = (
            _table(service_client, "categories").select("id, name").in_("id", sorted(ids)).execute()
        )
    except Exception:  # the name is only a hint for the reviewer
        logger.warning("category name lookup failed", exc_info=True)
        return {}
    return {str(r["id"]): str(r["name"]) for r in _rows(response) if r.get("name")}


@canonical_router.get("", response_model=list[CanonicalQueueItem])
def list_pending_canonical_products(
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    status: Annotated[str, Query(min_length=1, max_length=40)] = "pending_moderation",
) -> list[CanonicalQueueItem]:
    if status != "pending_moderation":
        raise AppError(
            code="validation_error",
            message="Only pending_moderation status is supported",
            http_status=422,
            details={"status": status},
        )
    response = (
        _table(service_client, "products")
        .select("id, name, slug, brand, description, spec, category_id, status, updated_at")
        .eq("status", "pending_moderation")
        .order("updated_at", desc=False)
        .execute()
    )
    rows = _rows(response)
    category_names = _category_names(
        service_client, {str(row["category_id"]) for row in rows if row.get("category_id")}
    )
    items: list[CanonicalQueueItem] = []
    for row in rows:
        product_id = str(row["id"])
        vendor_id, vendor_name, listing_id, price_ngwee = _load_submitter_context(
            service_client, product_id
        )
        updated_raw = row.get("updated_at")
        updated_at = (
            datetime.fromisoformat(str(updated_raw).replace("Z", "+00:00"))
            if updated_raw
            else datetime.now(UTC)
        )
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=UTC)
        brand = row.get("brand")
        raw_spec = row.get("spec")
        items.append(
            CanonicalQueueItem(
                description=row.get("description"),
                spec=raw_spec if isinstance(raw_spec, dict) else {},
                id=UUID(product_id),
                name=str(row["name"]),
                slug=str(row["slug"]),
                brand=str(brand) if isinstance(brand, str) else None,
                category_id=UUID(str(row["category_id"])),
                category_name=category_names.get(str(row["category_id"])),
                status=str(row["status"]),
                vendor_id=vendor_id,
                vendor_display_name=vendor_name,
                listing_id=listing_id,
                image_urls=_load_canonical_images(service_client, product_id),
                price_ngwee=price_ngwee,
                updated_at=updated_at,
            )
        )
    return items


def _seed_canonical_photos(service_client: ServiceRoleClient, product_id: str) -> int:
    """Approval adopts the proposing listing's photos as the product's (flag-gated).

    Best effort: a photo-seeding failure must never undo or block moderation.
    """
    client = service_client.client
    if not shared_photos_enabled(client):
        return 0
    try:
        return seed_canonical_images_from_listings(client, product_id)
    except Exception:
        logger.warning("canonical photo seeding failed", exc_info=True)
        return 0


class CanonicalDetailsPatch(BaseModel):
    """Admin edit of the catalog text vendors cannot change (slug stays fixed)."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    brand: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def require_a_change(self) -> CanonicalDetailsPatch:
        if not self.model_fields_set & {"name", "description", "brand"}:
            raise ValueError("at least one of name, description, brand is required")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be cleared")
        if self.name is not None:
            self.name = self.name.strip()
            if len(self.name) < 2:
                raise ValueError("name must have at least 2 characters")
        return self


class CanonicalDetailsResponse(BaseModel):
    product_id: UUID
    name: str
    description: str | None = None
    brand: str | None = None


@canonical_router.patch("/{product_id}", response_model=CanonicalDetailsResponse)
def patch_canonical_product_details(
    product_id: UUID,
    body: CanonicalDetailsPatch,
    current_user: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CanonicalDetailsResponse:
    product_id_str = str(product_id)
    current = dict(_load_product(service_client, product_id_str))
    if current.get("status") == "merged":
        raise AppError(
            code="product_merged",
            message="A merged product cannot be edited; edit the survivor",
            http_status=409,
        )
    changes: dict[str, Any] = {}
    if "name" in body.model_fields_set and body.name is not None:
        changes["name"] = body.name.strip()
    if "description" in body.model_fields_set:
        changes["description"] = (body.description or "").strip() or None
    if "brand" in body.model_fields_set:
        changes["brand"] = (body.brand or "").strip() or None
    response = _table(service_client, "products").update(changes).eq("id", product_id_str).execute()
    rows = _rows(response)
    updated = rows[0] if rows else {**current, **changes}
    recorder.record(
        action="admin.products.canonical.details",
        entity_type="product",
        entity_id=product_id_str,
        before={key: current.get(key) for key in changes},
        after={**changes, "actor_id": current_user.id},
    )
    return CanonicalDetailsResponse(
        product_id=product_id,
        name=str(updated.get("name") or changes.get("name") or current["name"]),
        description=updated.get("description", changes.get("description")),
        brand=updated.get("brand", changes.get("brand")),
    )


def _tell_shops_product_not_accepted(
    service_client: ServiceRoleClient, product_id: str, result: dict[str, Any]
) -> None:
    """Tell each shop whose listing was removed that the product was not accepted.

    Without this the listing just disappears. Never raises: the decision is already made.
    """
    for vendor_id in result.get("vendor_ids") or []:
        try:
            enqueue_outbox_row(
                service_client.client,
                event_type="product_not_accepted",
                entity_id=f"{product_id}:{vendor_id}",
                channel="email",
                template="product_not_accepted",
                payload={
                    "vendor_id": str(vendor_id),
                    "product_id": product_id,
                    "title": result.get("product_name") or "",
                    "note": result.get("reason") or "",
                },
            )
        except Exception:
            logger.warning(
                "product-not-accepted notification failed for %s", vendor_id, exc_info=True
            )


def _decision_already_logged(
    service_client: ServiceRoleClient, action: str, product_id: str
) -> bool:
    """True when the audit log already holds this decision for the product (fails open)."""
    try:
        rows = _rows(
            _table(service_client, "audit_log")
            .select("id")
            .eq("action", action)
            .eq("entity_id", product_id)
            .limit(1)
            .execute()
        )
    except Exception:
        logger.warning("audit lookup failed for %s", product_id, exc_info=True)
        return False
    return bool(rows)


@canonical_router.patch("/{product_id}/status", response_model=CanonicalStatusResponse)
def patch_canonical_product_status(
    product_id: UUID,
    body: CanonicalStatusPatch,
    current_user: Annotated[CurrentUser, Depends(require_moderator())],
    service_client: Annotated[ServiceRoleClient, Depends(get_supabase_client)],
    recorder: Annotated[AdminAuditRecorder, Depends(get_admin_audit_recorder)],
) -> CanonicalStatusResponse:
    product_id_str = str(product_id)
    before_product = _load_product(service_client, product_id_str)
    before = {
        "status": before_product.get("status"),
        "name": before_product.get("name"),
        "slug": before_product.get("slug"),
    }
    result, idempotent = transition_canonical_moderation(
        product_id=product_id_str,
        target_status=body.status,
        reason=body.reason,
        service_client=service_client,
    )
    after = {
        "status": result["status"],
        "listings_updated": result["listings_updated"],
        "reason": result.get("reason"),
        "actor_id": current_user.id,
    }
    if str(result["status"]) == "active":
        seeded = _seed_canonical_photos(service_client, product_id_str)
        if seeded:
            after["canonical_images_seeded"] = seeded
    if str(result["status"]) == "rejected":
        _tell_shops_product_not_accepted(service_client, product_id_str, result)
    action = f"admin.products.canonical.{body.status}"
    # An identical repeat (a double click, a replayed request) changed nothing, so it must
    # not add a second line saying this admin made the decision. But a first try can fail
    # after the status was already changed and before its line was written; then the
    # repeat is the only chance to log it, so it is skipped only when a line exists.
    if not idempotent or not _decision_already_logged(service_client, action, product_id_str):
        recorder.record(
            action=action,
            entity_type="product",
            entity_id=product_id_str,
            before=before,
            after=after,
        )
    return CanonicalStatusResponse(
        product_id=product_id,
        status=str(result["status"]),
        listings_updated=int(result["listings_updated"]),
        idempotent=idempotent,
    )


admin_router.include_router(products_router)
admin_router.include_router(canonical_router)
