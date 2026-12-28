"""Display titles for enquiry subjects, so an inbox can say what each thread is about."""

from __future__ import annotations

from typing import Any

from app.services.business.access import fetch_business_buyer
from app.services.cart.grouping import listing_display_title

#: subject_kind → (table, columns needed to name the subject, statuses a buyer may see)
_SOURCES: dict[str, tuple[str, str, str]] = {
    "listing": (
        "vendor_listings",
        "id, status, wholesale, title_override, products(name)",
        "active",
    ),
    "event": ("events", "id, status, title", "published"),
    "service": ("services", "id, status, title", "active"),
}


def subject_titles(client: Any, threads: list[dict[str, Any]], *, user_id: str) -> dict[str, str]:
    """``subject_id`` → title for one page of threads; one query per subject kind.

    A shop always sees the names of its own subjects. A buyer gets a title only
    while the subject is still visible to them: a listing that was withdrawn or
    became wholesale-only (D36) must not be re-disclosed through an old thread.
    """
    titles: dict[str, str] = {}
    verified: bool | None = None
    for kind, (table, columns, live_status) in _SOURCES.items():
        of_kind = [t for t in threads if t.get("subject_kind") == kind]
        if not of_kind:
            continue
        ids = sorted({str(t["subject_id"]) for t in of_kind})
        as_buyer = {str(t["subject_id"]) for t in of_kind if str(t.get("customer_id")) == user_id}
        data = getattr(client.table(table).select(columns).in_("id", ids).execute(), "data", None)
        for row in data if isinstance(data, list) else []:
            if not isinstance(row, dict):
                continue
            subject_id = str(row.get("id"))
            if subject_id in as_buyer:
                if row.get("status") != live_status:
                    continue
                if row.get("wholesale"):
                    if verified is None:
                        buyer = fetch_business_buyer(client, user_id)
                        verified = bool(buyer and buyer.get("status") == "verified")
                    if not verified:
                        continue
            title = listing_display_title(row) if kind == "listing" else row.get("title")
            if isinstance(title, str) and title.strip():
                titles[subject_id] = title.strip()
    return titles
