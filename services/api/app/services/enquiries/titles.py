"""Display titles for enquiry subjects, so an inbox can say what each thread is about."""

from __future__ import annotations

from typing import Any

from app.services.cart.grouping import listing_display_title

#: subject_kind → (table, columns needed to name the subject)
_SOURCES: dict[str, tuple[str, str]] = {
    "listing": ("vendor_listings", "id, title_override, products(name)"),
    "event": ("events", "id, title"),
    "service": ("services", "id, title"),
}


def subject_titles(client: Any, threads: list[dict[str, Any]]) -> dict[str, str]:
    """``subject_id`` → title for one page of threads; one query per subject kind."""
    titles: dict[str, str] = {}
    for kind, (table, columns) in _SOURCES.items():
        ids = sorted({str(t["subject_id"]) for t in threads if t.get("subject_kind") == kind})
        if not ids:
            continue
        data = getattr(client.table(table).select(columns).in_("id", ids).execute(), "data", None)
        for row in data if isinstance(data, list) else []:
            if not isinstance(row, dict):
                continue
            title = listing_display_title(row) if kind == "listing" else row.get("title")
            if isinstance(title, str) and title.strip():
                titles[str(row.get("id"))] = title.strip()
    return titles
