"""Listing pre-check: admin review flags only (never blocks or edits prices)."""

from __future__ import annotations

import logging
import statistics
from decimal import Decimal
from typing import Any

from app.routers.admin_products import _cloudinary_delivery_url
from app.services.admin_category_ai import cost_log
from app.services.admin_category_ai.clients import call_openrouter_chat
from app.services.admin_category_ai.guard import (
    consume_daily_quota,
    estimate_cost_micros,
    is_admin_ai_enabled,
    raise_if_monthly_killed,
    record_admin_ai_spend,
)
from app.services.listing_ai_assist.flags_guard import (
    assert_openrouter_assist_allowed,
    is_precheck_enabled,
)
from app.services.listing_ai_assist.review_flags import insert_flag
from app.services.moderation.prohibited import screen_listing

logger = logging.getLogger(__name__)

ACTION = "listing_precheck"
FAKE_COMPARE_AT_RATIO = Decimal("1.35")
PRICE_ANOMALY_LOW = Decimal("0.45")
PRICE_ANOMALY_HIGH = Decimal("2.75")
PHOTO_SYSTEM = (
    "You check whether a product photo plausibly matches a short listing title. "
    'Reply ONLY JSON: {"mismatch": boolean, "confidence": "low"|"medium"|"high", '
    '"note": string}. Never mention prices. If unsure, mismatch=false.'
)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _single_row(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    return data if isinstance(data, dict) else None


def _listing_title(row: dict[str, Any], product: dict[str, Any] | None) -> str:
    override = row.get("title_override")
    if isinstance(override, str) and override.strip():
        return override.strip()
    if product and isinstance(product.get("name"), str):
        return str(product["name"])
    desc = row.get("description")
    if isinstance(desc, str) and desc.strip():
        return desc.strip()[:120]
    return "Listing"


def _check_fake_compare_at(
    client: Any,
    *,
    listing: dict[str, Any],
    vendor_id: str,
    listing_id: str,
    product_id: str | None,
) -> None:
    price = int(listing.get("price_ngwee") or 0)
    compare = listing.get("compare_at_ngwee")
    if price <= 0 or compare is None:
        return
    try:
        compare_int = int(compare)
    except (TypeError, ValueError):
        return
    if compare_int <= price:
        return
    ratio = Decimal(compare_int) / Decimal(price)
    if ratio < FAKE_COMPARE_AT_RATIO:
        return
    insert_flag(
        client,
        flag_kind="fake_compare_at",
        summary=":warning: Compare-at price looks inflated vs current price",
        detail={
            "price_ngwee": price,
            "compare_at_ngwee": compare_int,
            "ratio": float(ratio),
        },
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )


def _check_price_anomaly(
    client: Any,
    *,
    listing: dict[str, Any],
    vendor_id: str,
    listing_id: str,
    product_id: str | None,
) -> None:
    price = int(listing.get("price_ngwee") or 0)
    if price <= 0:
        return
    query = client.table("vendor_listings").select("price_ngwee").eq("status", "active")
    if product_id:
        query = query.eq("product_id", product_id)
    else:
        cat = listing.get("category_id")
        if not cat:
            return
        query = query.eq("category_id", str(cat))
    peers = [
        int(r["price_ngwee"])
        for r in _rows(query.neq("id", listing_id).limit(40).execute())
        if r.get("price_ngwee") is not None
    ]
    if len(peers) < 3:
        return
    median = int(statistics.median(peers))
    if median <= 0:
        return
    ratio = Decimal(price) / Decimal(median)
    if PRICE_ANOMALY_LOW <= ratio <= PRICE_ANOMALY_HIGH:
        return
    direction = "low" if ratio < PRICE_ANOMALY_LOW else "high"
    insert_flag(
        client,
        flag_kind="price_anomaly",
        summary=f":warning: Price looks unusually {direction} vs comparable listings",
        detail={
            "price_ngwee": price,
            "peer_median_ngwee": median,
            "ratio_to_median": float(ratio),
            "peer_count": len(peers),
        },
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )


def _check_banned_keywords(
    client: Any,
    *,
    title: str,
    description: str | None,
    category_name: str | None,
    vendor_id: str,
    listing_id: str,
    product_id: str | None,
) -> None:
    guard = screen_listing(title=title, description=description, category=category_name)
    if guard.allowed:
        return
    insert_flag(
        client,
        flag_kind="banned_keyword",
        summary=":warning: Listing text matches a banned-item pattern",
        detail={
            "reason": guard.reason,
            "matched": guard.matched,
        },
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )


async def _check_photo_mismatch(
    client: Any,
    *,
    listing_id: str,
    title: str,
    image_url: str,
    actor_id: str,
    vendor_id: str,
    product_id: str | None,
) -> None:
    assert_openrouter_assist_allowed(client)
    raise_if_monthly_killed(client, "text")
    consume_daily_quota(client=client, kind="text")
    user = (
        f"Title: {title}\n"
        f"Image URL: {image_url}\n"
        "Does the photo show the product described by the title?"
    )
    try:
        parsed, model, tokens, _sources = await call_openrouter_chat(
            system=PHOTO_SYSTEM,
            user=user,
            max_tokens=200,
        )
        micros = estimate_cost_micros(kind="text", units=tokens, model=model, client=client)
        record_admin_ai_spend(client=client, micros=micros, kind="text")
        cost_log.write_cost_log(
            client,
            actor_id=actor_id,
            kind="text",
            action=ACTION,
            model=model,
            units=tokens,
            est_cost_usd_micros=micros,
            outcome="success",
            detail={"listing_id": listing_id, "check": "photo_mismatch"},
        )
    except Exception:
        logger.warning(
            "Photo pre-check model call failed for listing %s", listing_id, exc_info=True
        )
        cost_log.write_cost_log(
            client,
            actor_id=actor_id,
            kind="text",
            action=ACTION,
            model=None,
            units=0,
            est_cost_usd_micros=0,
            outcome="failure",
            detail={"listing_id": listing_id, "check": "photo_mismatch"},
        )
        return

    if not isinstance(parsed, dict) or not parsed.get("mismatch"):
        return
    note = str(parsed.get("note") or "Photo may not match the product title.")
    insert_flag(
        client,
        flag_kind="photo_mismatch",
        summary=":warning: Photo may not match the product",
        detail={"note": note[:400], "confidence": parsed.get("confidence"), "image_url": image_url},
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )


async def run_listing_precheck(
    client: Any,
    *,
    listing_id: str,
    actor_id: str,
) -> int:
    """Run rule + optional AI checks; return number of flags written."""
    if not is_precheck_enabled(client):
        return 0

    listing = _single_row(
        client.table("vendor_listings")
        .select(
            "id,vendor_id,product_id,category_id,title_override,description,"
            "price_ngwee,compare_at_ngwee,status"
        )
        .eq("id", listing_id)
        .maybe_single()
        .execute()
    )
    if listing is None:
        return 0

    vendor_id = str(listing.get("vendor_id") or "")
    product_id = str(listing["product_id"]) if listing.get("product_id") else None
    product: dict[str, Any] | None = None
    category_name: str | None = None
    if product_id:
        product = _single_row(
            client.table("products")
            .select("name,brand,category_id")
            .eq("id", product_id)
            .maybe_single()
            .execute()
        )
        if product and product.get("category_id"):
            cat = _single_row(
                client.table("categories")
                .select("name")
                .eq("id", str(product["category_id"]))
                .maybe_single()
                .execute()
            )
            if cat:
                category_name = str(cat.get("name") or "") or None
    elif listing.get("category_id"):
        cat = _single_row(
            client.table("categories")
            .select("name")
            .eq("id", str(listing["category_id"]))
            .maybe_single()
            .execute()
        )
        if cat:
            category_name = str(cat.get("name") or "") or None

    title = _listing_title(listing, product)
    raw_desc = listing.get("description")
    description = raw_desc if isinstance(raw_desc, str) else None

    _check_fake_compare_at(
        client,
        listing=listing,
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )
    _check_price_anomaly(
        client,
        listing=listing,
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )
    _check_banned_keywords(
        client,
        title=title,
        description=description,
        category_name=category_name,
        vendor_id=vendor_id,
        listing_id=listing_id,
        product_id=product_id,
    )

    images = _rows(
        client.table("listing_images")
        .select("cloudinary_public_id")
        .eq("listing_id", listing_id)
        .order("position")
        .limit(1)
        .execute()
    )
    public_id = (
        str(images[0]["cloudinary_public_id"])
        if images and images[0].get("cloudinary_public_id")
        else None
    )
    image_url = _cloudinary_delivery_url(public_id) if public_id else None
    if image_url and is_admin_ai_enabled(client):
        try:
            await _check_photo_mismatch(
                client,
                listing_id=listing_id,
                title=title,
                image_url=image_url,
                actor_id=actor_id,
                vendor_id=vendor_id,
                product_id=product_id,
            )
        except Exception:
            logger.warning("Photo mismatch check skipped", exc_info=True)

    return 0