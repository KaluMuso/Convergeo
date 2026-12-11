"""Deep links for marketing notification payloads (email / WhatsApp)."""

from __future__ import annotations

import os

_LOCALES = frozenset({"en", "bem", "nya", "fr", "zh"})


def _site_base() -> str:
    return os.environ.get("PUBLIC_SITE_URL", "https://vergeo5.com").rstrip("/")


def customer_marketing_urls(*, locale: str) -> dict[str, str]:
    """Checkout recovery and notification preference links (no PII)."""
    loc = locale if locale in _LOCALES else "en"
    base = _site_base()
    return {
        "checkout_url": f"{base}/{loc}/checkout",
        "unsubscribe_url": f"{base}/{loc}/account/preferences",
    }


def order_review_url(*, locale: str, order_id: str) -> str:
    loc = locale if locale in _LOCALES else "en"
    return f"{_site_base()}/{loc}/account/orders/{order_id}"