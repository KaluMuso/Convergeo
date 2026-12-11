"""Server-side product-class rules for listing create (attach + quick list)."""

from __future__ import annotations

from typing import Any, Literal

from app.errors import AppError
from app.schemas.vendor_listing import ProductClass
from app.services.listings.field_errors import listing_issue

LISTING_CLASS_ADMIN_ROLES = frozenset({"admin", "superadmin", "moderator"})
STANDALONE_PRODUCT_CLASSES = frozenset({"D", "E"})


def roles_from_jwt_claims(claims: dict[str, Any] | None) -> frozenset[str]:
    """Read ``app_metadata.roles`` from verified JWT claims (custom access-token hook)."""
    if not claims:
        return frozenset()
    app_metadata = claims.get("app_metadata")
    if not isinstance(app_metadata, dict):
        return frozenset()
    raw_roles = app_metadata.get("roles")
    if not isinstance(raw_roles, list):
        return frozenset()
    roles: set[str] = set()
    for role in raw_roles:
        if isinstance(role, str) and role.strip():
            roles.add(role.strip())
    return frozenset(roles)


def listing_actor_roles(
    *, db_roles: frozenset[str], jwt_claims: dict[str, Any] | None
) -> frozenset[str]:
    return db_roles | roles_from_jwt_claims(jwt_claims)


def can_pick_listing_product_class(roles: frozenset[str]) -> bool:
    return bool(roles & LISTING_CLASS_ADMIN_ROLES)


def quick_list_default_product_class(*, can_pick: bool) -> ProductClass:
    return "C" if can_pick else "D"


def listing_form_policy(
    *, db_roles: frozenset[str], jwt_claims: dict[str, Any] | None
) -> dict[str, Any]:
    effective = listing_actor_roles(db_roles=db_roles, jwt_claims=jwt_claims)
    can_pick = can_pick_listing_product_class(effective)
    return {
        "can_pick_product_class": can_pick,
        "quick_list_default_product_class": quick_list_default_product_class(can_pick=can_pick),
    }


def enforce_non_attach_staff_only_product_class(
    *,
    actor_roles: frozenset[str],
    product_class: ProductClass,
    mode: Literal["attach", "new_canonical", "quick_list"],
) -> None:
    """Class D/E on attach or new_canonical is staff-only; quick_list keeps the existing seam."""
    if mode == "quick_list":
        return
    if product_class not in STANDALONE_PRODUCT_CLASSES:
        return
    if can_pick_listing_product_class(actor_roles):
        return
    raise AppError(
        code="staff_only_product_class",
        message="This product class is limited to platform staff",
        http_status=403,
        details={
            "message_key": "vendor.listings.errors.staffOnlyProductClass",
            "product_class": product_class,
            "mode": mode,
            "fields": [listing_issue("product_class", "staff_only_product_class")],
        },
    )


def enforce_attach_product_class(
    *,
    actor_roles: frozenset[str],
    requested_class: ProductClass,
    canonical_class: ProductClass,
) -> ProductClass:
    """Catalogue attach must follow ``products.product_class``; reject forged classes."""
    enforce_non_attach_staff_only_product_class(
        actor_roles=actor_roles,
        product_class=requested_class,
        mode="attach",
    )
    if requested_class != canonical_class:
        raise AppError(
            code="attach_product_class_mismatch",
            message="Listing product class must match the canonical product",
            http_status=422,
            details={
                "message_key": "vendor.listings.errors.attachProductClassMismatch",
                "product_class": requested_class,
                "canonical_product_class": canonical_class,
                "fields": [listing_issue("product_class", "attach_product_class_mismatch")],
            },
        )
    if canonical_class in STANDALONE_PRODUCT_CLASSES and not can_pick_listing_product_class(
        actor_roles
    ):
        raise AppError(
            code="staff_only_product_class",
            message="This product class is limited to platform staff",
            http_status=403,
            details={
                "message_key": "vendor.listings.errors.staffOnlyProductClass",
                "product_class": canonical_class,
                "mode": "attach",
                "fields": [listing_issue("product_class", "staff_only_product_class")],
            },
        )
    return canonical_class