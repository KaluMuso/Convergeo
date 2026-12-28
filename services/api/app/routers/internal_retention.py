"""n8n tick: evaluate price-drop / back-in-stock subscriptions and saved-search
alerts, enqueueing notifications through the existing ``notification_outbox``
(idempotent via its UNIQUE dedupe key). Never sends directly.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.internal_token import InternalTokenMisconfigured, resolve_internal_token, tokens_match
from app.deps import get_supabase_client
from app.errors import AppError
from app.services.db_chunk import chunked_in_query, fetch_all_rows
from app.services.listings.availability import is_listing_available
from app.services.notifications.alert_email import hidden_listing_ids, item_facts
from app.services.notifications.alert_unsubscribe import alert_emails_enabled
from app.services.notifications.dedupe import build_dedupe_key, enqueue_outbox_row
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

router = APIRouter(prefix="/internal/retention", tags=["internal-retention"])

_INTERNAL_TOKEN_ENV = "INTERNAL_RETENTION_TOKEN"
_DEFAULT_INTERNAL_TOKEN = "dev-internal-retention"
SEARCH_SCAN = 200  # matches read per page
SEARCH_PAGES = 10  # pages per search per run; the next run carries on after them
MATCH_CAP = 50
SEND_SLACK = timedelta(minutes=5)  # a queued row is stamped just after its run starts
FREQUENCY_INTERVAL = {
    "instant": timedelta(hours=1),
    "daily": timedelta(days=1),
    "weekly": timedelta(days=7),
}
LISTING_COLUMNS = (
    "id, price_ngwee, status, stock_mode, stock_qty, min_steps, moq, product_class, "
    "fulfilment_mode, vendor_capacity_per_week, title_override, vendor_id, product_id, wholesale"
)


async def require_internal_retention_token(request: Request) -> None:
    try:
        expected = resolve_internal_token(_INTERNAL_TOKEN_ENV, dev_default=_DEFAULT_INTERNAL_TOKEN)
    except InternalTokenMisconfigured as exc:
        raise AppError(code="configuration_error", message=str(exc), http_status=503) from exc
    provided = request.headers.get("X-Internal-Token")
    if not tokens_match(provided, expected):
        raise AppError(
            code="unauthorized", message="Invalid or missing internal token", http_status=401
        )


class TickResult(BaseModel):
    price_drop_enqueued: int = 0
    back_in_stock_enqueued: int = 0
    saved_search_enqueued: int = 0


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [dict(row) for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _in_stock(row: dict[str, Any]) -> bool:
    return is_listing_available(
        str(row.get("stock_mode") or "tracked"),
        row.get("stock_qty"),
        min_steps=int(row.get("min_steps") or 1),
        moq=int(row.get("moq") or 1),
        product_class=str(row.get("product_class") or "A"),
        fulfilment_mode=str(row.get("fulfilment_mode") or "stocked"),
        vendor_capacity_per_week=row.get("vendor_capacity_per_week"),
    )


def _email_waiting(client: Any, template: str, alert_id: str) -> bool:
    """Is an email for this alert still queued? It reads the live facts when it goes."""
    return bool(
        _rows(
            client.table("notification_outbox")
            .select("id")
            .eq("status", "pending")
            .eq("template", template)
            .eq("payload->>alert_id", alert_id)
            .limit(1)
            .execute()
        )
    )


def run_listing_alerts(client: Any, *, now: datetime, result: TickResult) -> None:
    subs = fetch_all_rows(
        lambda: (
            client.table("listing_alert_subscriptions")
            .select(
                "id, user_id, listing_id, kind, baseline_price_ngwee, target_price_ngwee, "
                "last_notified_at"
            )
            .eq("active", True)
        )
    )
    listing_ids = sorted({str(sub["listing_id"]) for sub in subs})
    if not listing_ids:
        return
    listings = {
        str(row["id"]): row
        for row in chunked_in_query(
            listing_ids,
            run=lambda chunk: (
                client.table("vendor_listings").select(LISTING_COLUMNS).in_("id", chunk).execute()
            ),
        )
        if row.get("status") == "active"
    }
    for hidden in hidden_listing_ids(client, list(listings.values())):
        listings.pop(hidden, None)
    by_email = alert_emails_enabled()
    channel = "email" if by_email else "whatsapp"
    for sub in subs:
        listing = listings.get(str(sub["listing_id"]))
        if listing is None:
            continue
        price = int(listing["price_ngwee"])
        payload = {
            "recipient_id": str(sub["user_id"]),
            "listing_id": str(sub["listing_id"]),
            "price_ngwee": price,
        }
        # An alert can fire again (sold out before sending, or set again), so an email
        # key also names the last time it fired; otherwise the repeat is silently dropped.
        repeat = ""
        if by_email:
            payload["alert_id"] = str(sub["id"])
            repeat = f":{sub.get('last_notified_at') or 'first'}"
        if sub["kind"] == "price_drop":
            baseline = int(sub.get("baseline_price_ngwee") or price)
            target = sub.get("target_price_ngwee")
            dropped = price < baseline and (target is None or price <= int(target))
            if not dropped or not _in_stock(listing):
                continue
            if by_email and item_facts(client, listing) is None:
                continue  # hidden shop or product: it could not be sent, so wait
            if by_email and _email_waiting(client, "price_drop_alert", str(sub["id"])):
                continue  # one waiting email keeps the price the customer last knew
            enqueue_outbox_row(
                client,
                event_type="price_drop",
                entity_id=f"{sub['id']}:{price}{repeat}",
                channel=channel,
                template="price_drop_alert",
                payload={**payload, "previous_price_ngwee": baseline},
            )
            client.table("listing_alert_subscriptions").update(
                {"baseline_price_ngwee": price, "last_notified_at": now.isoformat()}
            ).eq("id", sub["id"]).execute()
            result.price_drop_enqueued += 1
        elif sub["kind"] == "back_in_stock" and _in_stock(listing):
            if by_email and item_facts(client, listing) is None:
                continue
            waiting = by_email and _email_waiting(client, "back_in_stock_alert", str(sub["id"]))
            if not waiting:
                enqueue_outbox_row(
                    client,
                    event_type="back_in_stock",
                    entity_id=f"{sub['id']}:{now.date().isoformat()}{repeat}",
                    channel=channel,
                    template="back_in_stock_alert",
                    payload=payload,
                )
            # One-shot: the shopper re-subscribes if it sells out again.
            client.table("listing_alert_subscriptions").update(
                {"active": False, "last_notified_at": now.isoformat()}
            ).eq("id", sub["id"]).execute()
            result.back_in_stock_enqueued += 0 if waiting else 1


def _shown_to_shoppers(client: Any, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Search documents include wholesale and demo offers: they must not raise an alert."""
    ids = [str(match["entity_id"]) for match in matches]
    listings = chunked_in_query(
        ids,
        run=lambda chunk: (
            client.table("vendor_listings").select("id, wholesale").in_("id", chunk).execute()
        ),
    )
    hidden = hidden_listing_ids(client, listings)
    return [match for match in matches if str(match["entity_id"]) not in hidden]


def _search_matches(client: Any, search: dict[str, Any], *, after: str, until: str) -> Any:
    """Listings matching a saved search changed in (``after``, ``until``], not yet ordered.

    ``until`` is when the run started: a listing changed during the scan is left for the
    next run, so the checkpoint never falls behind something already alerted.
    """
    query = (
        client.table("search_documents")
        .select("id, entity_id, updated_at")
        .eq("entity_kind", "listing")
        .eq("is_public", True)
        .gt("updated_at", after)
        .lte("updated_at", until)
    )
    text = str(search.get("query") or "").strip()
    if text:
        escaped = text.replace("%", r"\%").replace("_", r"\_")
        query = query.ilike("title", f"%{escaped}%")
    filters = search.get("filters") or {}
    if isinstance(filters, dict):
        if filters.get("category_path"):
            query = query.like("category_path", f"{filters['category_path']}%")
        if isinstance(filters.get("max_price"), int):
            query = query.lte("price_min_ngwee", filters["max_price"])
        if isinstance(filters.get("min_price"), int):
            query = query.gte("price_min_ngwee", filters["min_price"])
    return query


def _rows_changed_at(
    client: Any, search: dict[str, Any], at: str, *, after: str, until: str
) -> list[dict[str, Any]]:
    """Every match changed at exactly ``at``."""
    return fetch_all_rows(
        lambda: _search_matches(client, search, after=after, until=until).eq("updated_at", at)
    )


def _read_matches(
    client: Any, search: dict[str, Any], *, after: str, until: str
) -> tuple[list[dict[str, Any]], str | None]:
    """Visible matches, oldest change first, and where to carry on (``None``: read them all).

    Every row up to the returned time has been looked at: one bulk update gives many
    rows the same ``updated_at``, so a page is never left part way through such a group.
    """
    found: list[dict[str, Any]] = []
    cursor = after
    for _ in range(SEARCH_PAGES):
        page = _rows(
            _search_matches(client, search, after=cursor, until=until)
            .order("updated_at")
            .limit(SEARCH_SCAN)
            .execute()
        )
        if len(page) < SEARCH_SCAN:
            return found + _shown_to_shoppers(client, page), None
        cursor = str(page[-1]["updated_at"])
        batch = [row for row in page if str(row["updated_at"]) != cursor]
        batch += _rows_changed_at(client, search, cursor, after=after, until=until)
        found += _shown_to_shoppers(client, batch)
        if len(found) >= MATCH_CAP:
            break
    return found, cursor


def _alerted_since(client: Any, search_id: str, since: datetime) -> bool:
    return bool(
        _rows(
            client.table("notification_outbox")
            .select("id")
            .eq("template", "saved_search_alert")
            .eq("payload->>saved_search_id", search_id)
            .gt("created_at", since.isoformat())
            .limit(1)
            .execute()
        )
    )


def _scanned_to(client: Any, key: str) -> str | None:
    """Where the scan behind an already queued alert ended."""
    rows = _rows(
        client.table("notification_outbox")
        .select("payload")
        .eq("dedupe_key", key)
        .limit(1)
        .execute()
    )
    payload = rows[0].get("payload") if rows else None
    end = payload.get("scanned_to") if isinstance(payload, dict) else None
    return str(end) if end else None


def run_saved_search_alerts(client: Any, *, now: datetime, result: TickResult) -> None:
    searches = fetch_all_rows(
        lambda: (
            client.table("saved_searches")
            .select("id, user_id, query, filters, alert_frequency, last_alerted_at, created_at")
            .eq("alert_enabled", True)
        )
    )
    for search in searches:
        interval = FREQUENCY_INTERVAL.get(str(search.get("alert_frequency")), timedelta(days=1))
        last_raw = search.get("last_alerted_at") or search.get("created_at")
        last = (
            datetime.fromisoformat(str(last_raw).replace("Z", "+00:00"))
            if last_raw
            else now - interval
        )
        if now - last < interval:
            continue
        # A part-read search keeps an older checkpoint, so it can look due straight
        # after an alert. Leave it unread until the chosen interval has passed.
        if _alerted_since(client, str(search["id"]), now - interval + SEND_SLACK):
            continue
        matches, stopped_at = _read_matches(
            client, search, after=last.isoformat(), until=now.isoformat()
        )
        checkpoint = stopped_at or now.isoformat()
        if matches:
            # Named by where the scan started: a re-run repeats the key, while a
            # later alert on the same day gets its own.
            entity_id = f"{search['id']}:{last.isoformat()}"
            queued = enqueue_outbox_row(
                client,
                event_type="saved_search",
                entity_id=entity_id,
                channel="whatsapp",
                template="saved_search_alert",
                payload={
                    "recipient_id": str(search["user_id"]),
                    "saved_search_id": str(search["id"]),
                    "match_count": min(len(matches), MATCH_CAP),
                    "scanned_to": checkpoint,
                },
            )
            if queued is not None:
                result.saved_search_enqueued += 1
            else:
                # An earlier run queued it and lost its checkpoint write. Carry on
                # from where that alert's scan ended, so later changes are still told.
                key = build_dedupe_key("saved_search", entity_id, "whatsapp")
                checkpoint = _scanned_to(client, key) or last.isoformat()
        client.table("saved_searches").update({"last_alerted_at": checkpoint}).eq(
            "id", search["id"]
        ).execute()


@router.post(
    "/alerts-tick",
    response_model=TickResult,
    dependencies=[Depends(require_internal_retention_token)],
)
async def alerts_tick() -> TickResult:
    service = next(get_supabase_client())
    now = datetime.now(UTC)
    result = TickResult()
    run_listing_alerts(service.client, now=now, result=result)
    run_saved_search_alerts(service.client, now=now, result=result)
    return result
