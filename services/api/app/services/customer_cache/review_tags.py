"""Cache tag strings kept in sync with apps/customer/lib/product-reviews-cache.ts."""


def product_reviews_cache_tag(product_id: str) -> str:
    return f"reviews:{product_id}"


def product_cache_tag(slug: str) -> str:
    return f"product:{slug}"
