"""Internal n8n operational workflow data endpoints.

Logic stays in the API; n8n schedules and calls these endpoints. Sends are
enqueued to ``notification_outbox`` via the shared ``enqueue_outbox_row`` path
(M14-P01) and delivered by the notification-dispatch cron.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from app.core.internal_token import InternalTokenMisconfigured, resolve_internal_token, tokens_match
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.notifications.dispatcher import has_any_channel_enabled
from app.services.notifications.vendor_nudges import (
    FINISH_ID,
    enqueue_vendor_nudges,
    fetch_vendor_nudges,
    is_flag_enabled,
)
from fastapi import APIRouter, Depends, Request
from postgrest.exceptions import APIError

router = APIRouter(prefix="/internal/n8n", tags=["internal-n8n"])

_INTERNAL_TOKEN_ENV = "INTERNAL_N8N_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-n8n"
_FOUNDER_PHONE_ENV = "FOUNDER_WHATSAPP_E164"
_DEFAULT_FOUNDER_PHONE = "+260970000000"
_LOW_STOCK_THRESHOLD_KEY = "low_stock_threshold"
_DEFAULT_LOW_STOCK_THRESHOLD = 5
_ABANDONED_CART_FLAG = "abandoned_cart"
_BATCH_LIMIT = 100
_MARKETING_EVENT_TYPES = frozenset(
    {
        "review_request",
        "kyc_nudge",
        "abandoned_cart",
        "vendor_onboarding_nudge",
        "stale_listing_alert",
    },
)
_ISOLATABLE_OUTBOX_ERRORS = frozenset({"23502", "23503", "23514"})

KYC_STALLED_HOURS = 48
REVIEW_REQUEST_HOURS = 24
# Never ask about orders completed longer ago than this: switching the job on must not
# email the whole order history.
REVIEW_REQUEST_MAX_AGE_DAYS = 7
ONBOARDING_MIN_AGE_HOURS = 24
ONBOARDING_MAX_AGE_DAYS = 30
_ONBOARDING_CANDIDATE_LIMIT = 1000
STALE_LISTING_DAYS_KEY = "stale_listing_days"
DEFAULT_STALE_LISTING_DAYS = 30
PAYOUT_FAILURE_LOOKBACK_HOURS = 24


def _expected_internal_token() -> str:
    try:
        return resolve_internal_token(
            _INTERNAL_TOKEN_ENV,
            dev_default=_DEFAULT_INTERNAL_TOKEN,
        )
    except InternalTokenMisconfigured as exc:
        raise AppError(
            code="configuration_error",
            message=str(exc),
            http_status=503,
        ) from exc


async def require_internal_n8n_token(request: Request) -> None:
    """Guard n8n-facing endpoints — not publicly callable without the shared token."""
    expected = _expected_internal_token()
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized",
            message="Invalid or missing internal n8n token",
            http_status=401,
        )


def _table(client: Any, name: str) -> Any:
    return client.client.table(name)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = response.data
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _iso_now() -> datetime:
    return datetime.now(UTC)


def _founder_phone_e164() -> str:
    return os.environ.get(_FOUNDER_PHONE_ENV, _DEFAULT_FOUNDER_PHONE).strip()


def _read_platform_config_int(client: Any, key: str, default: int) -> int:
    response = (
        _table(client, "platform_config").select("value").eq("key", key).maybe_single().execute()
    )
    data = response.data if response is not None else None
    if not isinstance(data, dict):
        return default
    value = data.get("value")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return default


def _is_feature_flag_enabled(client: Any, flag: str) -> bool:
    response = (
        _table(client, "feature_flags").select("enabled").eq("flag", flag).maybe_single().execute()
    )
    data = response.data if response is not None else None
    if isinstance(data, dict):
        return bool(data.get("enabled"))
    return False


def _load_profiles(
    client: Any,
    user_ids: set[str],
) -> dict[str, dict[str, Any]]:
    if not user_ids:
        return {}
    response = (
        _table(client, "profiles")
        .select("id, phone, locale, display_name, notif_prefs")
        .in_("id", sorted(user_ids))
        .execute()
    )
    return {str(row["id"]): row for row in _rows(response) if row.get("id")}


def _existing_dedupe_keys(
    client: Any,
    *,
    event_type: str,
) -> set[str]:
    prefix = f"{event_type}:"
    response = (
        _table(client, "notification_outbox")
        .select("dedupe_key")
        .like("dedupe_key", f"{prefix}%")
        .limit(5000)
        .execute()
    )
    return {
        str(row["dedupe_key"]) for row in _rows(response) if isinstance(row.get("dedupe_key"), str)
    }


def _iso_week_label() -> str:
    iso = _iso_now().isocalendar()
    return f"{iso.year}W{iso.week:02d}"


def _envelope(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {"items": items, "count": len(items)}


def _tick_envelope(
    items: list[dict[str, Any]],
    *,
    enqueued: int,
    skipped: int,
) -> dict[str, Any]:
    return {
        "items": items,
        "count": len(items),
        "enqueued": enqueued,
        "skipped": skipped,
    }


def fetch_kyc_stalled(client: Any) -> list[dict[str, Any]]:
    """KYC records pending longer than 48h (stalled vendor applications)."""
    cutoff = (_iso_now() - timedelta(hours=KYC_STALLED_HOURS)).isoformat()
    response = (
        _table(client, "kyc_records")
        .select("id, vendor_id, tier, status, created_at, updated_at")
        .eq("status", "pending")
        .lt("updated_at", cutoff)
        .order("updated_at")
        .limit(_BATCH_LIMIT)
        .execute()
    )
    kyc_rows = _rows(response)
    if not kyc_rows:
        return []

    vendor_ids = {str(row["vendor_id"]) for row in kyc_rows if row.get("vendor_id")}
    vendor_response = (
        _table(client, "vendors")
        .select("id, owner_user_id, display_name, status")
        .in_("id", sorted(vendor_ids))
        .execute()
    )
    vendors_by_id = {str(row["id"]): row for row in _rows(vendor_response)}

    owner_ids = {
        str(vendor["owner_user_id"])
        for vendor in vendors_by_id.values()
        if vendor.get("owner_user_id")
    }
    profiles = _load_profiles(client, owner_ids)

    items: list[dict[str, Any]] = []
    for kyc in kyc_rows:
        vendor = vendors_by_id.get(str(kyc.get("vendor_id", "")))
        if vendor is None:
            continue
        owner_id = str(vendor.get("owner_user_id", ""))
        profile = profiles.get(owner_id, {})
        # Phone is optional: email reaches vendors while WhatsApp/SMS are off.
        phone = profile.get("phone")
        phone = phone.strip() if isinstance(phone, str) else ""
        items.append(
            {
                "kyc_record_id": str(kyc["id"]),
                "vendor_id": str(kyc["vendor_id"]),
                "vendor_name": str(vendor.get("display_name", "")),
                "tier": int(kyc.get("tier", 1)),
                "recipient_id": owner_id,
                "phone_e164": phone,
                "locale": str(profile.get("locale", "en")),
                "stalled_since": str(kyc.get("updated_at", "")),
            }
        )
    return items


def fetch_payout_failures(client: Any) -> list[dict[str, Any]]:
    """Recent failed payouts for founder alert."""
    cutoff = (_iso_now() - timedelta(hours=PAYOUT_FAILURE_LOOKBACK_HOURS)).isoformat()
    response = (
        _table(client, "payouts")
        .select("id, vendor_id, amount_ngwee, lenco_reference, status, updated_at")
        .eq("status", "failed")
        .gte("updated_at", cutoff)
        .order("updated_at", desc=True)
        .limit(_BATCH_LIMIT)
        .execute()
    )
    payout_rows = _rows(response)
    if not payout_rows:
        return []

    vendor_ids = {str(row["vendor_id"]) for row in payout_rows if row.get("vendor_id")}
    vendor_response = (
        _table(client, "vendors")
        .select("id, display_name, slug")
        .in_("id", sorted(vendor_ids))
        .execute()
    )
    vendors_by_id = {str(row["id"]): row for row in _rows(vendor_response)}
    founder_phone = _founder_phone_e164()

    items: list[dict[str, Any]] = []
    for payout in payout_rows:
        vendor = vendors_by_id.get(str(payout.get("vendor_id", "")))
        items.append(
            {
                "payout_id": str(payout["id"]),
                "vendor_id": str(payout["vendor_id"]),
                "vendor_name": str(vendor.get("display_name", "")) if vendor else "",
                "vendor_slug": str(vendor.get("slug", "")) if vendor else "",
                "amount_ngwee": int(payout.get("amount_ngwee", 0)),
                "lenco_reference": str(payout.get("lenco_reference", "")),
                "failed_at": str(payout.get("updated_at", "")),
                "recipient_id": "founder",
                "phone_e164": founder_phone,
                "locale": "en",
            }
        )
    return items


def fetch_low_stock(client: Any) -> list[dict[str, Any]]:
    """Active tracked listings at or below the low-stock threshold."""
    threshold = _read_platform_config_int(
        client,
        _LOW_STOCK_THRESHOLD_KEY,
        _DEFAULT_LOW_STOCK_THRESHOLD,
    )
    response = (
        _table(client, "vendor_listings")
        .select("id, vendor_id, title_override, stock_mode, stock_qty, status")
        .eq("status", "active")
        .eq("stock_mode", "tracked")
        .lte("stock_qty", threshold)
        .order("stock_qty")
        .limit(_BATCH_LIMIT)
        .execute()
    )
    listing_rows = _rows(response)
    if not listing_rows:
        return []

    vendor_ids = {str(row["vendor_id"]) for row in listing_rows if row.get("vendor_id")}
    vendor_response = (
        _table(client, "vendors")
        .select("id, owner_user_id, display_name")
        .in_("id", sorted(vendor_ids))
        .execute()
    )
    vendors_by_id = {str(row["id"]): row for row in _rows(vendor_response)}
    owner_ids = {
        str(vendor["owner_user_id"])
        for vendor in vendors_by_id.values()
        if vendor.get("owner_user_id")
    }
    profiles = _load_profiles(client, owner_ids)

    items: list[dict[str, Any]] = []
    for listing in listing_rows:
        vendor = vendors_by_id.get(str(listing.get("vendor_id", "")))
        if vendor is None:
            continue
        owner_id = str(vendor.get("owner_user_id", ""))
        profile = profiles.get(owner_id, {})
        # Phone is optional: email + in-app reach vendors while SMS/WhatsApp are off.
        phone = profile.get("phone")
        phone = phone.strip() if isinstance(phone, str) else ""
        stock_qty = listing.get("stock_qty")
        items.append(
            {
                "listing_id": str(listing["id"]),
                "vendor_id": str(listing["vendor_id"]),
                "vendor_name": str(vendor.get("display_name", "")),
                "title": str(listing.get("title_override") or "Listing"),
                "stock_qty": int(stock_qty) if stock_qty is not None else 0,
                "threshold": threshold,
                "dedupe_entity": f"{listing['id']}-{_iso_week_label()}",
                "recipient_id": owner_id,
                "phone_e164": phone,
                "locale": str(profile.get("locale", "en")),
            }
        )
    return items


def fetch_review_requests(client: Any) -> list[dict[str, Any]]:
    """Orders completed 24h-7d ago with no review and no prior review-request row."""
    now = _iso_now()
    completed_cutoff = (now - timedelta(hours=REVIEW_REQUEST_HOURS)).isoformat()
    oldest = (now - timedelta(days=REVIEW_REQUEST_MAX_AGE_DAYS)).isoformat()
    orders_response = (
        _table(client, "orders")
        .select("id, customer_id, vendor_id, status, updated_at")
        .eq("status", "completed")
        .gte("updated_at", oldest)
        .lt("updated_at", completed_cutoff)
        .order("updated_at")
        .limit(_BATCH_LIMIT)
        .execute()
    )
    order_rows = _rows(orders_response)
    if not order_rows:
        return []

    order_ids = [str(row["id"]) for row in order_rows]
    events_response = (
        _table(client, "order_events")
        .select("order_id, to_status, created_at")
        .in_("order_id", order_ids)
        .eq("to_status", "completed")
        .execute()
    )
    completed_at_by_order: dict[str, str] = {}
    for event in _rows(events_response):
        order_id = str(event.get("order_id", ""))
        created_at = str(event.get("created_at", ""))
        if order_id and created_at:
            existing = completed_at_by_order.get(order_id)
            if existing is None or created_at > existing:
                completed_at_by_order[order_id] = created_at

    existing_keys = _existing_dedupe_keys(client, event_type="review_request")
    reviewed_orders = _orders_with_reviews(client, order_ids)

    vendor_ids = {str(row["vendor_id"]) for row in order_rows if row.get("vendor_id")}
    vendor_response = (
        _table(client, "vendors").select("id, display_name").in_("id", sorted(vendor_ids)).execute()
    )
    vendors_by_id = {str(row["id"]): row for row in _rows(vendor_response)}

    customer_ids = {str(row["customer_id"]) for row in order_rows if row.get("customer_id")}
    profiles = _load_profiles(client, customer_ids)

    items: list[dict[str, Any]] = []
    for order in order_rows:
        order_id = str(order["id"])
        completed_at = completed_at_by_order.get(order_id) or str(order.get("updated_at", ""))
        if completed_at >= completed_cutoff:
            continue
        if order_id in reviewed_orders:
            continue
        # Same key shape the enqueue uses (channel "whatsapp" is the requested channel).
        dedupe_key = f"review_request:{order_id}:whatsapp"
        if dedupe_key in existing_keys:
            continue
        customer_id = str(order.get("customer_id", ""))
        if not customer_id:
            continue
        profile = profiles.get(customer_id, {})
        # Phone is optional: email reaches customers while WhatsApp/SMS are off.
        phone = profile.get("phone")
        phone = phone.strip() if isinstance(phone, str) else ""
        vendor = vendors_by_id.get(str(order.get("vendor_id", "")))
        vendor_name = str(vendor.get("display_name", "")) if vendor else ""
        items.append(
            {
                "order_id": order_id,
                "customer_id": customer_id,
                "vendor_name": vendor_name,
                "shop_name": vendor_name or "the seller",
                "completed_at": completed_at,
                "recipient_id": customer_id,
                "phone_e164": phone,
                "locale": str(profile.get("locale", "en")),
            }
        )
    return items


def _orders_with_reviews(client: Any, order_ids: list[str]) -> set[str]:
    """Order ids where at least one item already has a (non-removed) review."""
    if not order_ids:
        return set()
    item_rows = _rows(
        _table(client, "order_items").select("id, order_id").in_("order_id", order_ids).execute()
    )
    order_by_item = {str(r["id"]): str(r["order_id"]) for r in item_rows if r.get("id")}
    if not order_by_item:
        return set()
    review_rows = _rows(
        _table(client, "reviews")
        .select("order_item_id")
        .in_("order_item_id", sorted(order_by_item))
        .execute()
    )
    return {
        order_by_item[str(r["order_item_id"])]
        for r in review_rows
        if str(r.get("order_item_id", "")) in order_by_item
    }


def fetch_abandoned_carts(client: Any) -> list[dict[str, Any]]:
    """Abandoned-cart recovery candidates — empty while feature flag is OFF."""
    if not _is_feature_flag_enabled(client, _ABANDONED_CART_FLAG):
        return []

    cutoff = (_iso_now() - timedelta(hours=24)).isoformat()
    # Never mail old history when the flag is switched on: 24h to 48h only.
    oldest = (_iso_now() - timedelta(hours=48)).isoformat()
    response = (
        _table(client, "carts")
        .select("id, user_id, status, updated_at")
        .eq("status", "abandoned")
        .gte("updated_at", oldest)
        .lt("updated_at", cutoff)
        .limit(_BATCH_LIMIT)
        .execute()
    )
    cart_rows = _rows(response)
    if not cart_rows:
        return []

    user_ids = {str(row["user_id"]) for row in cart_rows if row.get("user_id")}
    profiles = _load_profiles(client, user_ids)

    items: list[dict[str, Any]] = []
    for cart in cart_rows:
        user_id = cart.get("user_id")
        if not user_id:
            continue
        customer_id = str(user_id)
        profile = profiles.get(customer_id, {})
        phone = profile.get("phone")
        phone = phone.strip() if isinstance(phone, str) else ""
        items.append(
            {
                "cart_id": str(cart["id"]),
                "recipient_id": customer_id,
                "phone_e164": phone,
                "locale": str(profile.get("locale", "en")),
                "abandoned_at": str(cart.get("updated_at", "")),
            }
        )
    return items


def fetch_onboarding_nudges(client: Any) -> list[dict[str, Any]]:
    """Vendors 1-30 days old stuck on one onboarding step (email/in-app, never phone-only).

    Steps, first match wins: ``kyc`` (no verification submitted), ``payout`` (active, no
    payout number), ``listing`` (active, no active listing). One nudge per vendor per step.
    While the ``vendor_nudge_finish_id`` flag is on, the weekly "finish your ID" nudge
    replaces the ``kyc`` step so a vendor never gets both.
    """
    now = _iso_now()
    finish_id_on = is_flag_enabled(client, FINISH_ID.flag)
    newest = (now - timedelta(hours=ONBOARDING_MIN_AGE_HOURS)).isoformat()
    oldest = (now - timedelta(days=ONBOARDING_MAX_AGE_DAYS)).isoformat()
    vendor_rows = _rows(
        _table(client, "vendors")
        .select("id, owner_user_id, display_name, status, payout_msisdn, created_at")
        .in_("status", ["draft", "pending_kyc", "active"])
        .gte("created_at", oldest)
        .lt("created_at", newest)
        .order("created_at")
        .limit(_ONBOARDING_CANDIDATE_LIMIT)
        .execute()
    )
    if not vendor_rows:
        return []
    vendor_ids = sorted(str(row["id"]) for row in vendor_rows)
    kyc_vendors: set[str] = set()
    listing_vendors: set[str] = set()
    for start in range(0, len(vendor_ids), 100):
        chunk = vendor_ids[start : start + 100]
        kyc_vendors |= {
            str(r["vendor_id"])
            for r in _rows(
                _table(client, "kyc_records").select("vendor_id").in_("vendor_id", chunk).execute()
            )
        }
        listing_vendors |= {
            str(r["vendor_id"])
            for r in _rows(
                _table(client, "vendor_listings")
                .select("vendor_id")
                .in_("vendor_id", chunk)
                .eq("status", "active")
                .execute()
            )
        }
    profiles = _load_profiles(
        client, {str(row["owner_user_id"]) for row in vendor_rows if row.get("owner_user_id")}
    )
    steps = {
        "kyc": "submit your ID and business details under Verification",
        "payout": "add your Mobile Money payout number under Payouts",
        "listing": "publish your first listing",
    }
    items: list[dict[str, Any]] = []
    for vendor in vendor_rows:
        if len(items) >= _BATCH_LIMIT:
            break  # cap applies to vendors that are actually stuck, not to all candidates
        vendor_id = str(vendor["id"])
        status = str(vendor.get("status", ""))
        step: str | None = None
        if status in ("draft", "pending_kyc") and vendor_id not in kyc_vendors:
            if finish_id_on:
                continue
            step = "kyc"
        elif status == "active" and not str(vendor.get("payout_msisdn") or "").strip():
            step = "payout"
        elif status == "active" and vendor_id not in listing_vendors:
            step = "listing"
        owner_id = str(vendor.get("owner_user_id") or "")
        if step is None or not owner_id:
            continue
        profile = profiles.get(owner_id, {})
        phone = profile.get("phone")
        items.append(
            {
                "vendor_id": vendor_id,
                "step": step,
                "dedupe_entity": f"{vendor_id}-{step}",
                "nudge_step": steps[step],
                "shop_name": str(vendor.get("display_name") or "your shop"),
                "recipient_id": owner_id,
                "phone_e164": phone.strip() if isinstance(phone, str) else "",
                "locale": str(profile.get("locale", "en")),
            }
        )
    return items


def fetch_stale_listings(client: Any) -> list[dict[str, Any]]:
    """One row per vendor with active listings untouched for N days (default 30)."""
    days = _read_platform_config_int(client, STALE_LISTING_DAYS_KEY, DEFAULT_STALE_LISTING_DAYS)
    cutoff = (_iso_now() - timedelta(days=max(days, 1))).isoformat()
    listing_rows = _rows(
        _table(client, "vendor_listings")
        .select("id, vendor_id, title_override, updated_at")
        .eq("status", "active")
        .lt("updated_at", cutoff)
        .order("updated_at")
        .limit(_BATCH_LIMIT * 5)
        .execute()
    )
    if not listing_rows:
        return []
    by_vendor: dict[str, list[dict[str, Any]]] = {}
    for row in listing_rows:
        by_vendor.setdefault(str(row["vendor_id"]), []).append(row)
    vendor_rows = _rows(
        _table(client, "vendors")
        .select("id, owner_user_id, display_name, status")
        .in_("id", sorted(by_vendor))
        .eq("status", "active")
        .execute()
    )
    profiles = _load_profiles(
        client, {str(row["owner_user_id"]) for row in vendor_rows if row.get("owner_user_id")}
    )
    # Skip vendors already alerted this week, then rotate the start by ISO week so
    # vendors beyond the first batch are reached on later runs.
    week = _iso_week_label()
    already = _existing_dedupe_keys(client, event_type="stale_listing_alert")
    due = sorted(
        (v for v in vendor_rows if f"stale_listing_alert:{v['id']}-{week}:whatsapp" not in already),
        key=lambda v: str(v["id"]),
    )
    if len(due) > _BATCH_LIMIT:
        start = (_iso_now().isocalendar().week * _BATCH_LIMIT) % len(due)
        due = (due[start:] + due[:start])[:_BATCH_LIMIT]
    items: list[dict[str, Any]] = []
    for vendor in due:
        vendor_id = str(vendor["id"])
        owner_id = str(vendor.get("owner_user_id") or "")
        if not owner_id:
            continue
        listings = by_vendor.get(vendor_id, [])
        titles = [str(r.get("title_override") or "Listing") for r in listings[:3]]
        profile = profiles.get(owner_id, {})
        phone = profile.get("phone")
        items.append(
            {
                "vendor_id": vendor_id,
                "dedupe_entity": f"{vendor_id}-{_iso_week_label()}",
                "shop_name": str(vendor.get("display_name") or "your shop"),
                "stale_count": len(listings),
                "stale_titles": ", ".join(titles),
                "stale_days": days,
                "recipient_id": owner_id,
                "phone_e164": phone.strip() if isinstance(phone, str) else "",
                "locale": str(profile.get("locale", "en")),
            }
        )
    return items


_STALE_SUMMARY_LIMIT = 5000


def stale_listing_summary(client: Any) -> dict[str, Any]:
    """Counts for the admin digest: active listings with no stock or price update in N days.

    Any edit to a listing (price, stock, a sale decrementing stock) moves ``updated_at``,
    so "untouched" is the closest signal the schema has to "no stock or price update".
    """
    days = max(
        _read_platform_config_int(client, STALE_LISTING_DAYS_KEY, DEFAULT_STALE_LISTING_DAYS), 1
    )
    cutoff = (_iso_now() - timedelta(days=days)).isoformat()
    rows = _rows(
        _table(client, "vendor_listings")
        .select("vendor_id")
        .eq("status", "active")
        .lt("updated_at", cutoff)
        .limit(_STALE_SUMMARY_LIMIT)
        .execute()
    )
    return {
        "days": days,
        "listing_count": len(rows),
        "vendor_count": len({str(r["vendor_id"]) for r in rows if r.get("vendor_id")}),
        "truncated": len(rows) >= _STALE_SUMMARY_LIMIT,
    }


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def stale_admin_digest_line(summary: dict[str, Any], *, vendors_emailed: int | None = None) -> str:
    listings = _plural(int(summary["listing_count"]), "active listing")
    if summary.get("truncated"):
        listings = f"{summary['listing_count']}+ active listings"
    line = (
        f"Stale listings: {listings} in {_plural(int(summary['vendor_count']), 'shop')} "
        f"with no stock or price update for {summary['days']}+ days"
    )
    if vendors_emailed is not None:
        line += f"; {_plural(vendors_emailed, 'shop')} emailed this run"
    return line + "."


def _enqueue_items(
    client: Any,
    *,
    event_type: str,
    template: str,
    items: list[dict[str, Any]],
    entity_key: str,
) -> tuple[int, int]:
    enqueued = 0
    skipped = 0
    marketing = event_type in _MARKETING_EVENT_TYPES
    profiles_by_id: dict[str, dict[str, Any]] = {}
    if marketing and items:
        recipient_ids = {str(item["recipient_id"]) for item in items if item.get("recipient_id")}
        profiles_by_id = _load_profiles(client, recipient_ids)

    for item in items:
        if marketing:
            recipient_id = str(item.get("recipient_id", ""))
            profile = profiles_by_id.get(recipient_id, {})
            notif_prefs = profile.get("notif_prefs")
            prefs = notif_prefs if isinstance(notif_prefs, dict) else {}
            if not has_any_channel_enabled(prefs):
                skipped += 1
                continue
        entity_id = str(item.get("dedupe_entity") or item[entity_key])
        row = enqueue_outbox_row(
            client.client,
            event_type=event_type,
            entity_id=entity_id,
            channel="whatsapp",
            template=template,
            payload=item,
        )
        if row is None:
            skipped += 1
        else:
            enqueued += 1
    return enqueued, skipped


def _enqueue_low_stock_items(client: Any, items: list[dict[str, Any]]) -> tuple[int, int, int]:
    """Continue past individual insert failures, retaining the outbox dedupe gate."""
    enqueued = skipped = failed = 0
    for index, item in enumerate(items):
        try:
            row = enqueue_outbox_row(
                client.client,
                event_type="low_stock_alert",
                entity_id=str(item.get("dedupe_entity") or item["listing_id"]),
                channel="whatsapp",
                template="low_stock_alert",
                payload=item,
            )
        except APIError as exc:
            if getattr(exc, "code", None) not in _ISOLATABLE_OUTBOX_ERRORS:
                # Permission, connection and other systemic failures must not
                # fan out across the rest of the batch.
                raise AppError(
                    code="n8n_tick_enqueue_failure",
                    message="Low-stock enqueue failed; remaining listings were not attempted",
                    http_status=500,
                    details={
                        "count": len(items),
                        "enqueued": enqueued,
                        "skipped": skipped,
                        "failed": failed + 1,
                        "remaining": len(items) - index - 1,
                    },
                ) from exc
            # A row-level constraint failure may follow successful inserts.
            # Process remaining listings and fail the tick with counts only.
            failed += 1
            continue
        if row is None:
            skipped += 1
        else:
            enqueued += 1
    return enqueued, skipped, failed


@router.get(
    "/kyc-stalled",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def kyc_stalled(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_kyc_stalled(supabase))


@router.post(
    "/kyc-stalled/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def kyc_stalled_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_kyc_stalled(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="kyc_nudge",
        template="kyc_nudge",
        items=items,
        entity_key="kyc_record_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/payout-failures",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def payout_failures(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_payout_failures(supabase))


@router.post(
    "/payout-failures/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def payout_failures_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_payout_failures(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="payout_failure_alert",
        template="payout_failure_alert",
        items=items,
        entity_key="payout_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/low-stock",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def low_stock(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_low_stock(supabase))


@router.post(
    "/low-stock/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def low_stock_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_low_stock(supabase)
    enqueued, skipped, failed = _enqueue_low_stock_items(supabase, items)
    if failed:
        raise AppError(
            code="n8n_tick_partial_failure",
            message="Low-stock tick could not enqueue every listing",
            http_status=500,
            details={
                "count": len(items),
                "enqueued": enqueued,
                "skipped": skipped,
                "failed": failed,
            },
        )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/review-requests",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def review_requests(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_review_requests(supabase))


@router.post(
    "/review-requests/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def review_requests_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_review_requests(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="review_request",
        template="review_request",
        items=items,
        entity_key="order_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/abandoned-carts",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def abandoned_carts(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_abandoned_carts(supabase))


@router.post(
    "/abandoned-carts/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def abandoned_carts_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_abandoned_carts(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="abandoned_cart",
        template="abandoned_cart_recovery",
        items=items,
        entity_key="cart_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.post(
    "/preferred-badge/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def preferred_badge_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Recompute preferred-seller badges for all active vendors (D9).

    Idempotent: ``PreferredBadgeJob`` only writes when the badge bit flips.
    Eligibility requires ≥20 completed orders, avg rating ≥4.5, dispute rate
    <2%, cancel rate <5% (see ``app.services.kyc.badge``).
    """
    from app.services.kyc.badge import PreferredBadgeJob

    active_rows = _rows(_table(supabase, "vendors").select("id").eq("status", "active").execute())
    changes = PreferredBadgeJob(supabase).run()
    granted = sum(1 for change in changes if change.current and not change.previous)
    revoked = sum(1 for change in changes if not change.current and change.previous)
    return {
        "ok": True,
        "evaluated": len(active_rows),
        "changed": len(changes),
        "granted": granted,
        "revoked": revoked,
    }


# --- Courier dispatch v1: stale-request founder alert -------------------------

DISPATCH_STALE_MINUTES_KEY = "dispatch_stale_minutes"


def fetch_stale_dispatches(client: Any) -> list[dict[str, Any]]:
    """Dispatches ``requested`` > N minutes (default 45) with no courier acceptance.

    Returns nothing while the ``courier_dispatch`` flag is off. Recipient is the
    existing operator-alert channel (``FOUNDER_WHATSAPP_E164``) — the same one
    the payout-failure alert uses.
    """
    from app.services.dispatch import service as dispatch_service

    if not dispatch_service.is_courier_dispatch_enabled():
        return []
    minutes = _read_platform_config_int(
        client,
        DISPATCH_STALE_MINUTES_KEY,
        dispatch_service.STALE_REQUESTED_MINUTES_DEFAULT,
    )
    founder_phone = _founder_phone_e164()
    return [
        {
            "dispatch_id": str(row["dispatch_id"]),
            "order_id": str(row["order_id"]),
            "order_reference": str(row["order_reference"]),
            "courier_name": str(row.get("courier_name") or ""),
            "requested_at": str(row.get("requested_at") or ""),
            "minutes_waiting": int(row.get("minutes_waiting") or 0),
            "threshold_minutes": minutes,
            "to": founder_phone,
            "phone_e164": founder_phone,
            "locale": "en",
        }
        for row in dispatch_service.list_stale_requested(minutes=max(minutes, 1))
    ]


@router.get(
    "/dispatch-stale",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def dispatch_stale(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_stale_dispatches(supabase))


@router.post(
    "/dispatch-stale/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def dispatch_stale_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Enqueue ONE founder alert per stale dispatch (outbox dedupe on dispatch id)."""
    items = fetch_stale_dispatches(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="dispatch_stale_alert",
        template="dispatch_stale_alert",
        items=items,
        entity_key="dispatch_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/onboarding-nudges",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def onboarding_nudges(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_onboarding_nudges(supabase))


@router.post(
    "/onboarding-nudges/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def onboarding_nudges_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_onboarding_nudges(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="vendor_onboarding_nudge",
        template="vendor_onboarding_nudge",
        items=items,
        entity_key="vendor_id",
    )
    return _tick_envelope(items, enqueued=enqueued, skipped=skipped)


@router.get(
    "/stale-listings",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def stale_listings(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    return _envelope(fetch_stale_listings(supabase))


@router.post(
    "/stale-listings/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def stale_listings_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    items = fetch_stale_listings(supabase)
    enqueued, skipped = _enqueue_items(
        supabase,
        event_type="stale_listing_alert",
        template="stale_listing_alert",
        items=items,
        entity_key="vendor_id",
    )
    summary = stale_listing_summary(supabase)
    return {
        **_tick_envelope(items, enqueued=enqueued, skipped=skipped),
        "summary": summary,
        "admin_digest_line": stale_admin_digest_line(summary, vendors_emailed=enqueued),
    }


@router.get(
    "/vendor-nudges",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def vendor_nudges(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Read-only preview of every nudge type, flag on or off. Enqueues nothing."""
    items, flags = fetch_vendor_nudges(supabase, only_enabled=False)
    return {**_envelope(items), "flags": flags}


@router.post(
    "/vendor-nudges/tick",
    dependencies=[Depends(require_internal_n8n_token)],
)
async def vendor_nudges_tick(
    supabase: Annotated[Any, Depends(get_supabase_client)],
) -> dict[str, Any]:
    """Enqueue "add photos", "no stock" and "finish your ID" nudges for flags that are on."""
    items, flags = fetch_vendor_nudges(supabase, only_enabled=True)
    enqueued, skipped = enqueue_vendor_nudges(supabase, items)
    return {**_tick_envelope(items, enqueued=enqueued, skipped=skipped), "flags": flags}
