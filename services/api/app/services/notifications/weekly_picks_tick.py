"""Choose and queue the weekly picks emails (#1388). Never sends; see ``weekly_picks_email``.

Only customers who switched "Send me offers" on, with the recorded time, are looked at.
Items come from the same "For you" ranking as the home page. A customer with no recent
activity, or without enough new items, gets no email that week.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from app.logging import error_fields
from app.routers.catalog import CatalogCandidate, build_catalog_candidates
from app.services.home_feed.personalization import load_user_signals, rank_for_you
from app.services.identity import ServiceRoleClient, lookup_user_email
from app.services.notifications.dedupe import build_dedupe_key, enqueue_outbox_row
from app.services.notifications.dispatcher import (
    next_marketing_send_at,
    resolve_recipient_timezone,
)
from app.services.notifications.fallback import channel_consented, offers_email_consented
from app.services.notifications.weekly_picks_email import (
    MAX_LISTING_IDS,
    MIN_PICKS,
    WEEKLY_PICKS_TEMPLATE,
    live_picks,
    week_key,
    weekly_picks_enabled,
)
from pydantic import BaseModel

logger = logging.getLogger(__name__)

PAGE_SIZE = 100
#: An item is not repeated to the same customer within this many weeks.
NO_REPEAT_WEEKS = 4
#: Two weeks' emails never go back to back (e.g. Sunday then Monday).
MIN_GAP = timedelta(days=6)


class WeeklyPicksTickResult(BaseModel):
    enabled: bool = False
    checked: int = 0
    enqueued: int = 0
    failed: int = 0
    next_cursor: str | None = None


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def run_weekly_picks(
    service: ServiceRoleClient, *, now: datetime, after: str | None = None
) -> WeeklyPicksTickResult:
    """Queue at most one email per customer per week for one page of customers."""
    if not weekly_picks_enabled():
        return WeeklyPicksTickResult()
    client = service.client
    query = (
        client.table("profiles")
        .select("id, notif_prefs, deleted_at")
        .contains("notif_prefs", {"email": True, "marketing_email": True})
        .is_("deleted_at", "null")
    )
    if after:
        query = query.gt("id", after)
    customers = _rows(query.order("id").limit(PAGE_SIZE).execute())
    result = WeeklyPicksTickResult(
        enabled=True,
        checked=len(customers),
        next_cursor=str(customers[-1]["id"]) if len(customers) == PAGE_SIZE else None,
    )
    if not customers:
        return result
    candidates = build_catalog_candidates(client)
    for customer in customers:
        prefs = customer.get("notif_prefs")
        if (
            not isinstance(prefs, dict)
            or not channel_consented("email", prefs)
            or not offers_email_consented(prefs)
        ):
            continue
        try:
            # Inside the ``try``: one unreadable time zone must not stop the page.
            if _would_miss_its_week(prefs, now):
                continue
            if _queue_for(service, str(customer["id"]), candidates, now=now):
                result.enqueued += 1
        except Exception:
            # One customer's read failure must not cost the others; a re-run retries it.
            logger.warning("weekly picks failed for a customer", extra=error_fields())
            result.failed += 1
    return result


def _gap_starts_at(row: dict[str, Any], payload: dict[str, Any]) -> datetime:
    """When the email went out, or may have; otherwise when it was queued."""
    delivered = (row.get("status") == "sent" and not payload.get("_suppressed")) or bool(
        payload.get("delivery_unknown")
    )
    # Marking a row sent, or unclear, is what last moved its ``updated_at``.
    stamp = row["updated_at"] if delivered else row["created_at"]
    return datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))


def _would_miss_its_week(prefs: dict[str, Any], now: datetime) -> bool:
    """Quiet hours would hold the email into next week, where it is dropped unsent."""
    send_at = next_marketing_send_at(now, resolve_recipient_timezone(prefs, {}))
    return week_key(send_at) != week_key(now)


def _product_ids(client: Any, listing_ids: set[str]) -> set[str]:
    """Products behind the listings, including ones no longer offered in discovery."""
    if not listing_ids:
        return set()
    rows = _rows(
        client.table("vendor_listings")
        .select("product_id")
        .in_("id", sorted(listing_ids))
        .execute()
    )
    return {str(row["product_id"]) for row in rows if row.get("product_id")}


def _queue_for(
    service: ServiceRoleClient,
    user_id: str,
    candidates: list[CatalogCandidate],
    *,
    now: datetime,
) -> bool:
    client = service.client
    weeks = [week_key(now - timedelta(weeks=n)) for n in range(NO_REPEAT_WEEKS + 1)]
    keys = [build_dedupe_key(WEEKLY_PICKS_TEMPLATE, f"{user_id}:{week}", "email") for week in weeks]
    recent = _rows(
        client.table("notification_outbox")
        .select("dedupe_key, payload, created_at, status, updated_at")
        .in_("dedupe_key", keys)
        .execute()
    )
    shown: set[str] = set()
    for row in recent:
        payload = row.get("payload") or {}
        if row.get("dedupe_key") == keys[0] or now - _gap_starts_at(row, payload) < MIN_GAP:
            return False
        shown.update(str(i) for i in payload.get("listing_ids") or [])

    signals = load_user_signals(client, user_id, now=now)
    bought_products = _product_ids(client, signals.purchased_listing_ids)
    ranked = [
        row.listing.id
        for row in rank_for_you(candidates, signals).candidates
        # The same product from another shop is still the thing they just bought.
        if row.listing.id not in shown and row.listing.product_id not in bought_products
    ]
    picks = live_picks(client, ranked[:MAX_LISTING_IDS])
    if len(picks) < MIN_PICKS or not lookup_user_email(service, user_id=user_id):
        return False
    queued = enqueue_outbox_row(
        client,
        event_type=WEEKLY_PICKS_TEMPLATE,
        entity_id=f"{user_id}:{weeks[0]}",
        channel="email",
        template=WEEKLY_PICKS_TEMPLATE,
        payload={
            "recipient_id": user_id,
            "week": weeks[0],
            "listing_ids": [listing_id for listing_id, _pick in picks],
        },
    )
    return queued is not None
