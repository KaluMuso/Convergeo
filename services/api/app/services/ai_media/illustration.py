"""Illustration (`ai_illustration`): an extra image only, never the product photo.

The shop asks for one generated picture of its product name. The result is a candidate
(a `proposed` row, nothing on the listing). Accepting adds it to a later gallery slot.
The id of the asset contains `/illustration/`, so the "Illustration, not the actual
product" label travels with the asset and the customer app derives it from the id alone.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from app.core.ratelimit import bump_rate_counter
from app.errors import AppError
from app.media.cloudinary_signing import prefixed_folder
from app.services.admin_category_ai import clients, cost_log
from app.services.admin_category_ai.guard import (
    consume_daily_quota,
    estimate_cost_micros,
    lusaka_day_key,
    raise_if_monthly_killed,
    record_admin_ai_spend,
)
from app.services.ai_media import flags
from app.services.ai_media.marker import is_illustration
from app.services.listing_ai_assist import prompts
from app.services.listing_ai_assist.service import TABLE, _rows, record_decision
from app.services.vendor_plans.resolver import resolve_effective_plan

ACTION = "ai_illustration"
MAX_IMAGES = 8
# Mirrors routers/listing_images.EDITABLE_LISTING_STATUSES (attach has the same rule).
EDITABLE_STATUSES = frozenset({"draft", "active", "paused"})
VENDOR_DAILY_LIMIT = 3
NEGATIVE_PROMPT = (
    "text, letters, words, logos, brand marks, watermarks, price tags, people, hands, "
    "packaging claims, labels"
)


def _fail(code: str, key: str, status: int = 502) -> AppError:
    return AppError(code=code, message=key, http_status=status, details={"i18n_key": key})


def clean_name(name: str) -> str:
    """The only listing fact sent to the model; prices, links and contact details are refused."""
    text = " ".join(name.split())[:80]
    lowered = text.lower()
    if (
        len(text) < 2
        or prompts.has_price(text)
        or "http" in lowered
        or "www." in lowered
        or "@" in text
        or sum(ch.isdigit() for ch in text) >= 7
    ):
        raise _fail("ai_media.bad_name", "aiMedia.badName", 422)
    return text


def _owned_listing(client: Any, *, vendor_id: str, listing_id: str) -> None:
    rows = _rows(
        client.table("vendor_listings")
        .select("id,vendor_id,status")
        .eq("id", listing_id)
        .maybe_single()
        .execute()
    )
    if not rows or str(rows[0].get("vendor_id")) != vendor_id:
        raise AppError(code="not_found", message="Listing not found", http_status=404)
    status = str(rows[0].get("status", "draft"))
    if status not in EDITABLE_STATUSES:
        raise AppError(
            code="listing_not_editable",
            message="Listing status does not allow image changes",
            http_status=409,
            details={"listing_id": listing_id, "status": status},
        )


def _max_images(client: Any, vendor_id: str) -> int:
    """Hard cap of 8, lowered by the shop's plan photo cap (same rule as attach)."""
    plan = resolve_effective_plan(client, vendor_id)
    return min(MAX_IMAGES, plan.max_images_per_listing) if plan is not None else MAX_IMAGES


def _images(client: Any, listing_id: str) -> list[dict[str, Any]]:
    return _rows(
        client.table("listing_images")
        .select("id,position,cloudinary_public_id")
        .eq("listing_id", listing_id)
        .order("position")
        .execute()
    )


def _require_real_first_photo(images: list[dict[str, Any]], max_images: int = MAX_IMAGES) -> None:
    """An illustration may only be added next to a real photo in slot 1."""
    first = next((i for i in images if i.get("position") == 1), None)
    if first is None or is_illustration(str(first.get("cloudinary_public_id", ""))):
        raise _fail("ai_media.needs_real_photo", "aiMedia.needsRealPhoto", 422)
    if len(images) >= max_images:
        raise _fail("ai_media.gallery_full", "aiMedia.galleryFull", 409)


def _vendor_quota(client: Any, vendor_id: str) -> None:
    allowed, _retry = bump_rate_counter(
        scope="admin_ai_image",
        key=f"illustration:vendor:{vendor_id}:{lusaka_day_key()}",
        window=timedelta(hours=26),
        limit=VENDOR_DAILY_LIMIT,
        client=client,
    )
    if not allowed:
        raise _fail("ai_media.vendor_daily_cap", "aiMedia.vendorDailyCap", 429)


def _clearly_not_billed(exc: Exception) -> bool:
    """True only when no generation can have been charged (client error or not configured)."""
    if isinstance(exc, httpx.HTTPStatusError):
        return 400 <= exc.response.status_code < 500
    return isinstance(exc, RuntimeError) and "not configured" in str(exc)


async def run_illustration(
    client: Any,
    *,
    actor_id: str,
    vendor_id: str,
    listing_id: str,
    name: str,
    folder_prefix: str | None,
) -> dict[str, Any]:
    flags.assert_feature_on(client, flags.ILLUSTRATION)
    raise_if_monthly_killed(client, "image")
    _owned_listing(client, vendor_id=vendor_id, listing_id=listing_id)
    _require_real_first_photo(_images(client, listing_id), _max_images(client, vendor_id))
    subject = clean_name(name)
    _vendor_quota(client, vendor_id)
    consume_daily_quota(client=client, kind="image", units_per_request=clients.OPTION_COUNT)
    prompt = (
        f"A simple, clean studio illustration of: {subject}. Plain light background, "
        "centred, no text, no logos."
    )
    folder = prefixed_folder(f"listings/{vendor_id}/illustration", folder_prefix)
    micros = estimate_cost_micros(
        kind="image", units=clients.OPTION_COUNT, model="image_gen", client=client
    )
    try:
        raw = await clients.generate_image_options(
            kind="banner",
            prompt=prompt,
            negative_prompt=NEGATIVE_PROMPT,
            folder=folder,
            public_id_folder=folder,
        )
        if not raw or not raw[0].get("public_id"):
            raise RuntimeError("generate returned no public_id")
    except Exception as exc:
        # Only a refusal we are sure was not billed costs nothing. A timeout, a transport
        # error, a 5xx or a 200 with no usable id may still have been charged: count the
        # estimate (the vendor daily quota already limits repeats).
        charged = not _clearly_not_billed(exc)
        if charged:
            record_admin_ai_spend(client=client, micros=micros)
        cost_log.write_cost_log(
            client,
            actor_id=actor_id,
            kind="image",
            action=ACTION,
            model="cloudinary_gen",
            units=clients.OPTION_COUNT if charged else 0,
            est_cost_usd_micros=micros if charged else 0,
            outcome="failure",
            detail={"vendor_id": vendor_id, "error": str(exc)[:300], "counted": charged},
        )
        raise _fail("ai_media.failed", "aiMedia.failed") from exc
    record_admin_ai_spend(client=client, micros=micros)
    cost_log.write_cost_log(
        client,
        actor_id=actor_id,
        kind="image",
        action=ACTION,
        model="cloudinary_gen",
        units=clients.OPTION_COUNT,
        est_cost_usd_micros=micros,
        outcome="success",
        detail={"vendor_id": vendor_id, "listing_id": listing_id},
    )
    public_id = raw[0]["public_id"]
    inserted = _rows(
        client.table(TABLE)
        .insert(
            {
                "actor_id": actor_id,
                "actor_role": "vendor",
                "vendor_id": vendor_id,
                "subject_kind": "product",
                "subject_name": subject,
                "web_lookup": False,
                "output": {
                    "feature": "illustration",
                    "listing_id": listing_id,
                    "public_id": public_id,
                },
                "sources": [],
            }
        )
        .execute()
    )
    suggestion_id = str(inserted[0]["id"]) if inserted and inserted[0].get("id") else None
    return {"suggestion_id": suggestion_id, "public_id": public_id}


def accept_illustration(
    client: Any, *, actor_id: str, vendor_id: str, suggestion_id: str
) -> dict[str, Any]:
    """Add the proposed illustration to the listing (slot 2 or later) and audit the accept."""
    flags.assert_feature_on(client, flags.ILLUSTRATION)
    rows = _rows(
        client.table(TABLE)
        .select("id,actor_id,status,output")
        .eq("id", suggestion_id)
        .maybe_single()
        .execute()
    )
    row = rows[0] if rows else None
    output = row.get("output") if row else None
    if (
        row is None
        or str(row.get("actor_id")) != actor_id
        or not isinstance(output, dict)
        or output.get("feature") != "illustration"
    ):
        raise AppError(code="not_found", message="Suggestion not found", http_status=404)
    if row.get("status") != "proposed":
        raise _fail("ai_assist.already_decided", "aiAssist.alreadyDecided", 409)
    listing_id = str(output.get("listing_id"))
    public_id = str(output.get("public_id"))
    if not is_illustration(public_id):
        raise AppError(code="not_found", message="Suggestion not found", http_status=404)
    _owned_listing(client, vendor_id=vendor_id, listing_id=listing_id)
    images = _images(client, listing_id)
    _require_real_first_photo(images, _max_images(client, vendor_id))
    used = {int(i["position"]) for i in images}
    position = next(p for p in range(2, MAX_IMAGES + 1) if p not in used)
    inserted = (
        client.table("listing_images")
        .insert({"listing_id": listing_id, "cloudinary_public_id": public_id, "position": position})
        .execute()
    )
    rows = inserted.data or []
    image_id = str(rows[0].get("id", "")) if rows else ""
    record_decision(client, suggestion_id=suggestion_id, actor_id=actor_id, decision="accepted")
    return {
        "listing_id": listing_id,
        "image_id": image_id,
        "public_id": public_id,
        "position": position,
        "accepted_at": datetime.now(UTC).isoformat(),
    }
