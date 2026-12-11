from __future__ import annotations

from typing import Any

from app.services.vendor_coach.period import lusaka_period_key
from app.services.vendor_coach.polish import maybe_polish_coach_body
from app.services.vendor_coach.stats import collect_coach_stats_for_vendors
from app.services.vendor_coach.template import render_coach_message

FLAG = "vendor_coach"
FLAG_AI = "vendor_coach_ai_polish"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = response.data if response is not None else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


def _table(client: Any, name: str) -> Any:
    return client.client.table(name)


def _flag_enabled(client: Any, flag: str) -> bool:
    response = (
        _table(client, "feature_flags").select("enabled").eq("flag", flag).maybe_single().execute()
    )
    data = response.data if response is not None else None
    return bool(isinstance(data, dict) and data.get("enabled"))


def _load_active_vendors(client: Any) -> list[dict[str, Any]]:
    return _rows(
        _table(client, "vendors")
        .select("id, owner_user_id, display_name, status")
        .eq("status", "active")
        .execute()
    )


def _existing_period_keys(client: Any, *, period_key: str) -> set[str]:
    response = (
        _table(client, "vendor_coach_drafts")
        .select("vendor_id")
        .eq("period_key", period_key)
        .execute()
    )
    return {str(row["vendor_id"]) for row in _rows(response) if row.get("vendor_id")}


async def run_vendor_coach_tick(client: Any) -> dict[str, Any]:
    if not _flag_enabled(client, FLAG):
        return {"enabled": False, "created": 0, "skipped": 0, "drafts": []}

    period_key = lusaka_period_key()
    vendors = _load_active_vendors(client)
    already = _existing_period_keys(client, period_key=period_key)
    stats_by_vendor = collect_coach_stats_for_vendors(client, vendors=vendors)
    ai_enabled = _flag_enabled(client, FLAG_AI)

    created = 0
    skipped = 0
    drafts_out: list[dict[str, Any]] = []

    for vendor in vendors:
        vendor_id = str(vendor.get("id") or "")
        if not vendor_id or vendor_id in already:
            skipped += 1
            continue
        owner_id = str(vendor.get("owner_user_id") or "")
        if not owner_id:
            skipped += 1
            continue
        stats = stats_by_vendor.get(vendor_id)
        if stats is None:
            skipped += 1
            continue
        rendered = render_coach_message(
            shop_name=str(vendor.get("display_name") or "your shop"),
            stats=stats,
        )
        if rendered is None:
            skipped += 1
            continue
        subject, body = rendered
        body, polished = await maybe_polish_coach_body(body, enabled=ai_enabled)
        stats_payload = {
            "shop_name": str(vendor.get("display_name") or ""),
            "listings_without_photos": stats.listings_without_photos,
            "out_of_stock_listings": stats.out_of_stock_listings,
            "slow_response_orders": stats.slow_response_orders,
            "pending_orders": stats.pending_orders,
            "top_viewed_product_title": stats.top_viewed_product_title,
            "top_viewed_product_views": stats.top_viewed_product_views,
        }
        row = {
            "vendor_id": vendor_id,
            "owner_user_id": owner_id,
            "period_key": period_key,
            "stats": stats_payload,
            "subject": subject,
            "body_text": body,
            "ai_polished": polished,
            "status": "pending_review",
        }
        response = _table(client, "vendor_coach_drafts").insert(row).execute()
        inserted = _rows(response)
        if inserted:
            created += 1
            drafts_out.append(inserted[0])
        else:
            skipped += 1

    return {
        "enabled": True,
        "period_key": period_key,
        "created": created,
        "skipped": skipped,
        "drafts": drafts_out,
    }