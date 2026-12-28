"""Reusable HTML blocks for order emails (plain; the layout pass restyles them)."""

from __future__ import annotations

import html
from typing import Any

from app.services.payments.money import ngwee_to_major_str

RECOMMENDATION_TEMPLATES = frozenset({"order_confirmed", "order_delivered"})
MIN_PICKS = 4


def _safe_url(value: Any) -> str:
    url = str(value or "")
    return html.escape(url, quote=True) if url.startswith("https://") else ""


def build_recommendations_html(template: str, payload: dict[str, Any]) -> str:
    """'You may also like' block, or ``""`` unless there are at least four real picks."""
    picks = payload.get("recommendations")
    if template not in RECOMMENDATION_TEMPLATES or not isinstance(picks, list):
        return ""
    rows = pick_rows_html(picks)
    if len(rows) < MIN_PICKS:
        return ""
    return (
        '<h3 style="margin:24px 0 8px">You may also like</h3>'
        f'<ul style="padding:0;list-style:none">{"".join(rows)}</ul>'
    )


def pick_rows_html(picks: list[Any]) -> list[str]:
    """One ``<li>`` per valid pick (photo, linked title, price, real discount if any)."""
    rows: list[str] = []
    for pick in picks[:6]:
        if not isinstance(pick, dict) or not isinstance(pick.get("price_ngwee"), int):
            continue
        url = _safe_url(pick.get("item_url"))
        if not url:
            continue
        title = html.escape(str(pick.get("title") or "Item"))
        price = f"K{ngwee_to_major_str(pick['price_ngwee'])}"
        discount = ""
        percent = pick.get("discount_percent")
        compare_at = pick.get("compare_at_ngwee")
        if isinstance(percent, int) and isinstance(compare_at, int):
            discount = (
                f' <s style="color:#888">K{ngwee_to_major_str(compare_at)}</s>'
                f' <strong style="color:#b00020">-{percent}%</strong>'
            )
        image = _safe_url(pick.get("image_url"))
        img = (
            f'<img src="{image}" width="64" height="64" alt="" style="vertical-align:middle"> '
            if image
            else ""
        )
        rows.append(
            f'<li style="margin:8px 0">{img}<a href="{url}">{title}</a> {price}{discount}</li>'
        )
    return rows
