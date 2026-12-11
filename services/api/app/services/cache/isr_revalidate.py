"""Best-effort POST to the customer on-demand revalidate route (F3)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.env_guards import PROD_CUSTOMER_HOST, PROD_WWW_HOST
from app.services.coupons.store import flag_enabled
from app.services.stock.claim import run_sql_script, sql_uuid
from app.settings import get_settings

logger = logging.getLogger(__name__)

ISR_REVALIDATE_FLAG = "on_demand_revalidate"
COALESCE_SECONDS = 10.0
MAX_RETRIES = 3
RETRY_BACKOFF_SEC = 0.35

STAGING_CUSTOMER_ORIGINS = frozenset(
    {
        "https://customer.staging.vergeo5.com",
    }
)
PRODUCTION_CUSTOMER_ORIGINS = frozenset(
    {
        "https://vergeo5.com",
        f"https://{PROD_WWW_HOST}",
    }
)

_coalesce_lock = threading.Lock()
_last_enqueue_monotonic: dict[str, float] = {}


@dataclass(frozen=True, slots=True)
class ListingRefreshTags:
    listing_id: str
    product_id: str | None
    product_slug: str | None
    vendor_id: str
    vendor_slug: str | None
    category_id: str | None

    def as_tag_list(self) -> list[str]:
        tags = [f"listing:{self.listing_id}", f"vendor:{self.vendor_id}"]
        if self.product_id:
            tags.append(f"product:{self.product_id}")
        if self.product_slug:
            tags.append(f"product:{self.product_slug}")
        if self.vendor_slug:
            tags.append(f"vendor:{self.vendor_slug}")
        if self.category_id:
            tags.append(f"category:{self.category_id}")
        # Stable order for signing on the customer (sorts anyway).
        return sorted(set(tags))


def _normalize_origin(url: str) -> str | None:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}"


def allowed_customer_origins(env: str) -> frozenset[str]:
    if env == "staging":
        return STAGING_CUSTOMER_ORIGINS
    if env == "production":
        return PRODUCTION_CUSTOMER_ORIGINS
    return frozenset({"http://localhost:3000"})


def validate_revalidate_base_url(base_url: str, *, env: str) -> str | None:
    origin = _normalize_origin(base_url)
    if origin is None:
        return None
    allowed = allowed_customer_origins(env)
    if origin not in allowed:
        return None
    return origin.rstrip("/")


def _sign_payload(tags: list[str], ts: int, nonce: str, secret: str) -> str:
    body = json.dumps({"nonce": nonce, "tags": sorted(tags), "ts": ts})
    return hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()


def load_listing_refresh_tags(listing_id: str) -> ListingRefreshTags | None:
    result = run_sql_script(
        f"""
        SELECT
          vl.id::text,
          vl.product_id::text,
          p.slug,
          v.id::text,
          v.slug,
          p.category_id::text
        FROM public.vendor_listings vl
        JOIN public.vendors v ON v.id = vl.vendor_id
        LEFT JOIN public.products p ON p.id = vl.product_id
        WHERE vl.id = {sql_uuid(listing_id, "listing_id")}
        LIMIT 1;
        """
    )
    if not result.ok or not result.rows:
        return None
    parts = result.rows[0].split("|")
    if len(parts) != 6:
        return None
    listing, product_id, product_slug, vendor_id, vendor_slug, category_id = parts
    return ListingRefreshTags(
        listing_id=listing,
        product_id=product_id or None,
        product_slug=product_slug or None,
        vendor_id=vendor_id,
        vendor_slug=vendor_slug or None,
        category_id=category_id or None,
    )


def _post_revalidate(origin: str, tags: list[str]) -> None:
    settings = get_settings()
    secret = (getattr(settings, "revalidate_secret", None) or "").strip()
    if not secret:
        logger.warning("isr_revalidate skipped: REVALIDATE_SECRET not configured")
        return

    url = f"{origin}/api/revalidate"
    last_exc: Exception | None = None
    for attempt in range(MAX_RETRIES):
        ts = int(time.time())
        nonce = uuid.uuid4().hex
        signature = _sign_payload(tags, ts, nonce, secret)
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.post(
                    url,
                    json={"tags": tags, "ts": ts, "nonce": nonce},
                    headers={
                        "Content-Type": "application/json",
                        "x-revalidate-signature": signature,
                    },
                )
            if response.status_code in {204, 404}:
                return
            last_exc = RuntimeError(f"unexpected status {response.status_code}")
        except Exception as exc:  # noqa: BLE001 — best-effort; never propagate
            last_exc = exc
        time.sleep(RETRY_BACKOFF_SEC * (attempt + 1))
    if last_exc is not None:
        logger.warning("isr_revalidate failed for listing tags (redacted): %s", type(last_exc).__name__)


def _send_listing_refresh(listing_id: str) -> None:
    settings = get_settings()
    base = (getattr(settings, "revalidate_base_url", None) or "").strip()
    origin = validate_revalidate_base_url(base, env=settings.env)
    if origin is None:
        logger.warning(
            "isr_revalidate refused: REVALIDATE_BASE_URL mismatch for env=%s (secret not logged)",
            settings.env,
        )
        return

    tags_row = load_listing_refresh_tags(listing_id)
    if tags_row is None:
        return
    _post_revalidate(origin, tags_row.as_tag_list())


def enqueue_listing_isr_refresh_best_effort(
    service_client: Any,
    listing_id: str,
) -> None:
    """Coalesce to one refresh per listing / 10s; never raises."""
    try:
        if not flag_enabled(service_client, ISR_REVALIDATE_FLAG):
            return
    except Exception:  # noqa: BLE001
        return

    settings = get_settings()
    secret = (getattr(settings, "revalidate_secret", None) or "").strip()
    base = (getattr(settings, "revalidate_base_url", None) or "").strip()
    if not secret or not base:
        return
    if validate_revalidate_base_url(base, env=settings.env) is None:
        logger.warning(
            "isr_revalidate refused startup send: base URL not allowed for env=%s",
            settings.env,
        )
        return

    now = time.monotonic()
    with _coalesce_lock:
        last = _last_enqueue_monotonic.get(listing_id, 0.0)
        if now - last < COALESCE_SECONDS:
            return
        _last_enqueue_monotonic[listing_id] = now

    thread = threading.Thread(target=_send_listing_refresh, args=(listing_id,), daemon=True)
    thread.start()


def _reset_isr_coalesce_for_tests() -> None:
    with _coalesce_lock:
        _last_enqueue_monotonic.clear()