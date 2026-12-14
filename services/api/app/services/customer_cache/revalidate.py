"""Fire-and-forget on-demand ISR for the customer Next.js app."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from app.settings import get_settings

logger = logging.getLogger(__name__)


def revalidate_customer_cache(*, tags: list[str], paths: list[str] | None = None) -> None:
    settings = get_settings()
    url = settings.customer_revalidate_url.strip()
    secret = settings.customer_revalidate_secret.strip()
    if not url or not secret:
        return

    payload: dict[str, Any] = {"tags": tags}
    if paths:
        payload["paths"] = paths

    try:
        response = httpx.post(
            url,
            json=payload,
            headers={"x-revalidate-secret": secret},
            timeout=5.0,
        )
        if response.status_code >= 400:
            logger.warning(
                "customer_revalidate_failed",
                extra={"status": response.status_code, "tags": tags},
            )
    except Exception:
        logger.warning("customer_revalidate_error", extra={"tags": tags}, exc_info=True)


def revalidate_product_reviews(product_id: str, *, product_slug: str | None = None) -> None:
    from app.services.customer_cache.review_tags import product_reviews_cache_tag

    tags = [product_reviews_cache_tag(product_id), "reviews"]
    if product_slug:
        from app.services.customer_cache.review_tags import product_cache_tag

        tags.append(product_cache_tag(product_slug))
        tags.append("products")
    revalidate_customer_cache(tags=tags)