from __future__ import annotations

from typing import Any, Literal

InstallationFacet = Literal["yes", "no"]

SPEC_INSTALLATION_AVAILABLE = "installation_available"


def _spec_dict(product: dict[str, Any] | None) -> dict[str, Any]:
    if not product:
        return {}
    raw = product.get("spec")
    return raw if isinstance(raw, dict) else {}


def installation_facet_value(product: dict[str, Any] | None) -> InstallationFacet | None:
    """Map products.spec.installation_available to facet buckets yes/no."""
    raw = _spec_dict(product).get(SPEC_INSTALLATION_AVAILABLE)
    if raw is True or (isinstance(raw, str) and raw.strip().lower() in {"true", "yes", "y", "1"}):
        return "yes"
    if raw is False or (isinstance(raw, str) and raw.strip().lower() in {"false", "no", "n", "0"}):
        return "no"
    return None


def product_brand_value(product: dict[str, Any] | None) -> str | None:
    if not product:
        return None
    brand = product.get("brand")
    if not isinstance(brand, str):
        return None
    cleaned = brand.strip()
    return cleaned if cleaned else None
