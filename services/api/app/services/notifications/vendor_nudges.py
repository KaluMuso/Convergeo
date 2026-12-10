"""Vendor nudges driven by n8n: "add photos", "listings with no stock", "finish your ID".

Each nudge type sits behind its own ``feature_flags`` row (missing row = off). Delivery is
email plus the in-app bell only: rows are enqueued on the ``email`` channel and the
templates are email-only in the dispatcher, so nothing goes out on WhatsApp or SMS.

A vendor gets at most one nudge of each type per ``NUDGE_WINDOW_DAYS``. The outbox is the
nudge log: the dedupe entity is ``{vendor_id}-{YYYYMMDD}`` (the UNIQUE index stops a
second row on the same day) and the lookback below stops one on the next six days.
Vendors whose owner switched email off are left out before anything is enqueued.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from app.services.notifications.dedupe import enqueue_outbox_row, split_dedupe_key
from app.services.notifications.fallback import channel_enabled

NUDGE_WINDOW_DAYS = 7
FINISH_ID_MIN_AGE_HOURS = 24
FINISH_ID_MAX_AGE_DAYS = 30
BATCH_LIMIT = 100
_CANDIDATE_LIMIT = 1000
_CHUNK = 100
_SHARED_PHOTOS_FLAG = "shared_canonical_photos"
_TITLE_SAMPLE = 3
_INCOMPLETE_VENDOR_STATUSES = ("draft", "pending_kyc")
_MAX_CANDIDATE_PAGES = 20


@dataclass(frozen=True, slots=True)
class NudgeType:
    key: str
    template: str
    flag: str


ADD_PHOTOS = NudgeType("add_photos", "vendor_nudge_add_photos", "vendor_nudge_add_photos")
NO_STOCK = NudgeType("no_stock", "vendor_nudge_no_stock", "vendor_nudge_no_stock")
FINISH_ID = NudgeType("finish_id", "vendor_nudge_finish_id", "vendor_nudge_finish_id")
NUDGE_TYPES: tuple[NudgeType, ...] = (ADD_PHOTOS, NO_STOCK, FINISH_ID)


def _table(client: Any, name: str) -> Any:
    return client.client.table(name)


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None) if response is not None else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        return [data]
    return []


def _chunks(values: list[str]) -> list[list[str]]:
    return [values[start : start + _CHUNK] for start in range(0, len(values), _CHUNK)]


def is_flag_enabled(client: Any, flag: str) -> bool:
    response = (
        _table(client, "feature_flags").select("enabled").eq("flag", flag).maybe_single().execute()
    )
    data = getattr(response, "data", None) if response is not None else None
    return bool(data.get("enabled")) if isinstance(data, dict) else False


def _day_label(day: date) -> str:
    return day.strftime("%Y%m%d")


def _eligible_vendor_count(groups: dict[str, list[dict[str, Any]]], exclude: set[str]) -> int:
    return sum(1 for vendor_id in groups if vendor_id not in exclude)


def recently_nudged(client: Any, template: str, *, now: datetime) -> set[str]:
    """Vendor ids that already got this nudge in the last ``NUDGE_WINDOW_DAYS`` days."""
    oldest_date = (now - timedelta(days=NUDGE_WINDOW_DAYS - 1)).date()
    oldest = _day_label(oldest_date)
    window_start = datetime.combine(oldest_date, time.min, tzinfo=UTC)
    rows = _rows(
        _table(client, "notification_outbox")
        .select("dedupe_key")
        .eq("template", template)
        .gte("created_at", window_start.isoformat())
        .execute()
    )
    vendors: set[str] = set()
    for row in rows:
        key = row.get("dedupe_key")
        if not isinstance(key, str):
            continue
        _, entity = split_dedupe_key(key)
        vendor_id, _, day = entity.rpartition("-")
        if vendor_id and len(day) == 8 and day.isdigit() and day >= oldest:
            vendors.add(vendor_id)
    return vendors


def _load_vendors(client: Any, vendor_ids: set[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for chunk in _chunks(sorted(vendor_ids)):
        for row in _rows(
            _table(client, "vendors")
            .select("id, owner_user_id, display_name, status")
            .in_("id", chunk)
            .execute()
        ):
            if row.get("id"):
                out[str(row["id"])] = row
    return out


def _load_profiles(client: Any, user_ids: set[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for chunk in _chunks(sorted(user_ids)):
        for row in _rows(
            _table(client, "profiles").select("id, locale, notif_prefs").in_("id", chunk).execute()
        ):
            if row.get("id"):
                out[str(row["id"])] = row
    return out


def _email_allowed(profile: dict[str, Any]) -> bool:
    prefs = profile.get("notif_prefs")
    return channel_enabled("email", prefs if isinstance(prefs, dict) else {})


def _listing_ids_without_photos(
    client: Any, listings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not listings:
        return []
    with_photos: set[str] = set()
    for chunk in _chunks(sorted(str(row["id"]) for row in listings)):
        with_photos |= {
            str(r["listing_id"])
            for r in _rows(
                _table(client, "listing_images")
                .select("listing_id")
                .in_("listing_id", chunk)
                .execute()
            )
            if r.get("listing_id")
        }
    products_with_photos: set[str] = set()
    if is_flag_enabled(client, _SHARED_PHOTOS_FLAG):
        product_ids = sorted({str(r["product_id"]) for r in listings if r.get("product_id")})
        for chunk in _chunks(product_ids):
            products_with_photos |= {
                str(r["product_id"])
                for r in _rows(
                    _table(client, "product_images")
                    .select("product_id")
                    .in_("product_id", chunk)
                    .execute()
                )
                if r.get("product_id")
            }
    out: list[dict[str, Any]] = []
    for row in listings:
        if str(row["id"]) in with_photos:
            continue
        if row.get("product_id") and str(row["product_id"]) in products_with_photos:
            continue
        out.append(row)
    return out


def _listings_without_photos(
    client: Any, *, exclude_vendors: set[str] | None = None
) -> dict[str, list[dict[str, Any]]]:
    exclude = exclude_vendors or set()
    by_vendor: dict[str, list[dict[str, Any]]] = {}
    cursor: str | None = None
    for _ in range(_MAX_CANDIDATE_PAGES):
        if _eligible_vendor_count(by_vendor, exclude) >= BATCH_LIMIT:
            break
        query = (
            _table(client, "vendor_listings")
            .select("id, vendor_id, product_id, title_override, created_at")
            .eq("status", "active")
            .order("created_at")
            .limit(_CANDIDATE_LIMIT)
        )
        if cursor is not None:
            query = query.gt("created_at", cursor)
        page = _rows(query.execute())
        if not page:
            break
        for row in _listing_ids_without_photos(client, page):
            vendor_id = str(row["vendor_id"])
            if vendor_id in exclude:
                continue
            by_vendor.setdefault(vendor_id, []).append(row)
        cursor = str(page[-1].get("created_at") or "")
        if len(page) < _CANDIDATE_LIMIT:
            break
    return by_vendor


def _listings_without_stock(
    client: Any, *, exclude_vendors: set[str] | None = None
) -> dict[str, list[dict[str, Any]]]:
    exclude = exclude_vendors or set()
    by_vendor: dict[str, list[dict[str, Any]]] = {}
    cursor: str | None = None
    for _ in range(_MAX_CANDIDATE_PAGES):
        if _eligible_vendor_count(by_vendor, exclude) >= BATCH_LIMIT:
            break
        query = (
            _table(client, "vendor_listings")
            .select("id, vendor_id, title_override, updated_at")
            .eq("status", "active")
            .eq("stock_mode", "tracked")
            .eq("stock_qty", 0)
            .order("updated_at")
            .limit(_CANDIDATE_LIMIT)
        )
        if cursor is not None:
            query = query.gt("updated_at", cursor)
        page = _rows(query.execute())
        if not page:
            break
        for row in page:
            vendor_id = str(row["vendor_id"])
            if vendor_id in exclude:
                continue
            by_vendor.setdefault(vendor_id, []).append(row)
        cursor = str(page[-1].get("updated_at") or "")
        if len(page) < _CANDIDATE_LIMIT:
            break
    return by_vendor


def _vendors_with_unfinished_id(
    client: Any,
    *,
    now: datetime,
    exclude_vendors: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Vendors 24h-30d old whose ID check is not submitted, or was rejected over 24h ago.

    Submitted or under-review records wait on us, not on the vendor, so they are skipped.
    """
    exclude = exclude_vendors or set()
    newest = (now - timedelta(hours=FINISH_ID_MIN_AGE_HOURS)).isoformat()
    oldest = (now - timedelta(days=FINISH_ID_MAX_AGE_DAYS)).isoformat()
    vendors: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(_MAX_CANDIDATE_PAGES):
        if len([v for v in vendors if str(v["id"]) not in exclude]) >= BATCH_LIMIT:
            break
        query = (
            _table(client, "vendors")
            .select("id, owner_user_id, display_name, status, created_at")
            .in_("status", list(_INCOMPLETE_VENDOR_STATUSES))
            .gte("created_at", oldest)
            .lt("created_at", newest)
            .order("created_at")
            .limit(_CANDIDATE_LIMIT)
        )
        if cursor is not None:
            query = query.gt("created_at", cursor)
        page = _rows(query.execute())
        if not page:
            break
        latest: dict[str, dict[str, Any]] = {}
        for chunk in _chunks(sorted(str(v["id"]) for v in page)):
            for record in _rows(
                _table(client, "kyc_records")
                .select("vendor_id, status, updated_at")
                .in_("vendor_id", chunk)
                .execute()
            ):
                vendor_id = str(record.get("vendor_id") or "")
                seen = latest.get(vendor_id)
                if seen is None or str(record.get("updated_at") or "") > str(
                    seen.get("updated_at") or ""
                ):
                    latest[vendor_id] = record
        for vendor in page:
            vendor_id = str(vendor["id"])
            if vendor_id in exclude:
                continue
            last = latest.get(vendor_id)
            if last is None or (
                last.get("status") == "rejected" and str(last.get("updated_at") or "") < newest
            ):
                vendors.append(vendor)
        cursor = str(page[-1].get("created_at") or "")
        if len(page) < _CANDIDATE_LIMIT:
            break
    return vendors


def _item(
    nudge: NudgeType,
    vendor: dict[str, Any],
    profile: dict[str, Any],
    *,
    today: str,
    enabled: bool,
    listings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    vendor_id = str(vendor["id"])
    item: dict[str, Any] = {
        "nudge": nudge.key,
        "template": nudge.template,
        "flag_enabled": enabled,
        "vendor_id": vendor_id,
        "dedupe_entity": f"{vendor_id}-{today}",
        "shop_name": str(vendor.get("display_name") or "your shop"),
        "recipient_id": str(vendor.get("owner_user_id") or ""),
        "locale": str(profile.get("locale") or "en"),
    }
    if listings is not None:
        item["listing_count"] = len(listings)
        item["listing_titles"] = ", ".join(
            str(r.get("title_override") or "Listing") for r in listings[:_TITLE_SAMPLE]
        )
    return item


def fetch_vendor_nudges(
    client: Any,
    *,
    only_enabled: bool,
    now: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, bool]]:
    """Candidates per nudge type (at most ``BATCH_LIMIT`` each) and the flag state."""
    current = now or datetime.now(UTC)
    today = _day_label(current.date())
    flags = {nudge.key: is_flag_enabled(client, nudge.flag) for nudge in NUDGE_TYPES}

    listing_groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    unfinished: list[dict[str, Any]] = []
    already_by_key: dict[str, set[str]] = {}
    for nudge in NUDGE_TYPES:
        if only_enabled and not flags[nudge.key]:
            continue
        already = recently_nudged(client, nudge.template, now=current)
        already_by_key[nudge.key] = already
        if nudge is ADD_PHOTOS:
            listing_groups[nudge.key] = _listings_without_photos(client, exclude_vendors=already)
        elif nudge is NO_STOCK:
            listing_groups[nudge.key] = _listings_without_stock(client, exclude_vendors=already)
        else:
            unfinished = _vendors_with_unfinished_id(client, now=current, exclude_vendors=already)

    vendor_ids = {vid for groups in listing_groups.values() for vid in groups}
    vendors = _load_vendors(client, vendor_ids)
    for vendor in unfinished:
        vendors[str(vendor["id"])] = vendor
    profiles = _load_profiles(
        client, {str(v["owner_user_id"]) for v in vendors.values() if v.get("owner_user_id")}
    )

    items: list[dict[str, Any]] = []
    for nudge in NUDGE_TYPES:
        if only_enabled and not flags[nudge.key]:
            continue
        already = already_by_key.get(nudge.key, set())
        if nudge is FINISH_ID:
            targets: list[tuple[dict[str, Any], list[dict[str, Any]] | None]] = [
                (vendor, None) for vendor in unfinished
            ]
        else:
            groups = listing_groups.get(nudge.key, {})
            targets = [
                (vendors[vid], groups[vid])
                for vid in sorted(groups)
                if vid in vendors and vendors[vid].get("status") == "active"
            ]
        taken = 0
        for vendor, listings in targets:
            if taken >= BATCH_LIMIT:
                break
            vendor_id = str(vendor["id"])
            owner_id = str(vendor.get("owner_user_id") or "")
            if not owner_id or vendor_id in already:
                continue
            owner_profile = profiles.get(owner_id)
            if owner_profile is None or not _email_allowed(owner_profile):
                continue
            items.append(
                _item(
                    nudge,
                    vendor,
                    owner_profile,
                    today=today,
                    enabled=flags[nudge.key],
                    listings=listings,
                )
            )
            taken += 1
    return items, flags


def enqueue_vendor_nudges(client: Any, items: list[dict[str, Any]]) -> tuple[int, int]:
    enqueued = skipped = 0
    for item in items:
        row = enqueue_outbox_row(
            client.client,
            event_type=str(item["template"]),
            entity_id=str(item["dedupe_entity"]),
            channel="email",
            template=str(item["template"]),
            payload=item,
        )
        if row is None:
            skipped += 1
        else:
            enqueued += 1
    return enqueued, skipped