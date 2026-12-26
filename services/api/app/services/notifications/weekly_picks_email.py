"""Weekly picks email (#1388): off switch, live facts read at send time, and the message.

``WEEKLY_PICKS_EMAILS`` must be exactly ``true`` AND ``ALERT_UNSUBSCRIBE_SECRET`` must be a
real secret: no marketing email may leave without a working unsubscribe link. The tick
(``weekly_picks_tick.py``) queues only listing ids; prices, stock and visibility are read
again here just before sending. Consent is checked by the dispatcher
(``OFFERS_EMAIL_TEMPLATES``), again right before the provider call.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.services.notifications.alert_email import (
    AlertEmail,
    AlertFactsUnavailable,
    _in_stock,
    _ngwee,
)
from app.services.notifications.alert_unsubscribe import (
    MARKETING_PURPOSE,
    emails_switched_on,
    make_unsubscribe_token,
    one_click_unsubscribe_url,
    unsubscribe_page_url,
)
from app.services.notifications.email_blocks import pick_rows_html
from app.services.orders.email_recommendations import display_picks
from app.services.payments.money import ngwee_to_major_str

LUSAKA = ZoneInfo("Africa/Lusaka")
WEEKLY_PICKS_ENV = "WEEKLY_PICKS_EMAILS"
WEEKLY_PICKS_TEMPLATE = "weekly_picks"
MARKETING_UNSUBSCRIBE_PATH = "/marketing-email/unsubscribe"
PICKS_KEY = "live_picks"
#: Fewer real items than this means no email at all, never a padded one.
MIN_PICKS = 3
MAX_LISTING_IDS = 30
_MAX_SUBJECT_TITLE = 60
_LISTING_COLUMNS = (
    "id, vendor_id, product_id, title_override, price_ngwee, compare_at_ngwee, status, "
    "wholesale, sale_unit, stock_mode, stock_qty, min_steps, moq, product_class, "
    "fulfilment_mode, vendor_capacity_per_week"
)


def weekly_picks_enabled() -> bool:
    return emails_switched_on(WEEKLY_PICKS_ENV)


def week_key(now: datetime) -> str:
    """ISO week in Lusaka, e.g. ``2026-W49``."""
    year, week, _day = now.astimezone(LUSAKA).isocalendar()
    return f"{year}-W{week:02d}"


def _rows(response: Any) -> list[dict[str, Any]]:
    data = getattr(response, "data", None)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _sellable(row: dict[str, Any]) -> bool:
    """In stock, retail, and sold one by one, so the price shown is what one item costs."""
    return (
        row.get("status") == "active"
        and row.get("wholesale") is not True
        and str(row.get("sale_unit") or "each") == "each"
        and int(row.get("moq") or 1) == 1
        and int(row.get("min_steps") or 1) == 1
        and bool(row.get("product_id"))
        and _ngwee(row.get("price_ngwee")) is not None
        and _in_stock(row)
    )


def live_picks(client: Any, listing_ids: list[str]) -> list[tuple[str, dict[str, Any]]]:
    """``(listing id, display facts)`` of the ids a customer can see and buy now, in order."""
    if not listing_ids:
        return []
    found = {
        str(row["id"]): row
        for row in _rows(
            client.table("vendor_listings")
            .select(_LISTING_COLUMNS)
            .in_("id", listing_ids)
            .eq("status", "active")
            .execute()
        )
    }
    pool = [found[lid] for lid in dict.fromkeys(listing_ids) if lid in found]
    return display_picks(
        client,
        [row for row in pool if _sellable(row)],
        utm_medium="marketing",
        utm_campaign=WEEKLY_PICKS_TEMPLATE,
    )


def with_live_picks(
    client: Any, payload: dict[str, Any], recipient_id: str, *, now: datetime
) -> dict[str, Any] | None:
    """Send-time copy of ``payload`` with live items, or ``None`` when it must not go."""
    ids = payload.get("listing_ids")
    if (
        not weekly_picks_enabled()
        or payload.get("week") != week_key(now)  # held too long: next week has its own email
        or not isinstance(ids, list)
    ):
        return None
    try:
        account = _rows(
            client.table("profiles").select("id, deleted_at").eq("id", recipient_id).execute()
        )
        if not account or account[0].get("deleted_at"):
            return None
        picks = [pick for _id, pick in live_picks(client, [str(i) for i in ids[:MAX_LISTING_IDS]])]
    except Exception as exc:
        raise AlertFactsUnavailable from exc
    if len(picks) < MIN_PICKS:
        return None
    ready = {**payload, PICKS_KEY: {"items": picks, "user_id": recipient_id}}
    if not ready.get("email"):
        # A failed lookup must retry, not count as "this customer has no email".
        try:
            user = getattr(client.auth.admin.get_user_by_id(recipient_id), "user", None)
        except Exception as exc:
            raise AlertFactsUnavailable from exc
        address = getattr(user, "email", None)
        if address:
            ready["email"] = address
    return ready


def _text_line(pick: Mapping[str, Any]) -> str:
    line = f"{pick['title']}: K{ngwee_to_major_str(pick['price_ngwee'])}"
    if pick.get("discount_percent") is not None:
        before = ngwee_to_major_str(pick["compare_at_ngwee"])
        line += f" (was K{before}, -{pick['discount_percent']}%)"
    return f"{line}\n{pick['item_url']}"


def render_weekly_picks_email(
    template: str | None, payload: Mapping[str, Any]
) -> AlertEmail | None:
    """The finished email, or ``None`` when switched off or the live items are missing."""
    live = payload.get(PICKS_KEY)
    if (
        template != WEEKLY_PICKS_TEMPLATE
        or not weekly_picks_enabled()
        or not isinstance(live, dict)
    ):
        return None
    picks: list[dict[str, Any]] = live["items"]
    token = make_unsubscribe_token(str(live["user_id"]), purpose=MARKETING_PURPOSE)
    stop_url = unsubscribe_page_url(token, MARKETING_UNSUBSCRIBE_PATH)
    first = " ".join(str(picks[0]["title"]).split())
    if len(first) > _MAX_SUBJECT_TITLE:
        first = f"{first[: _MAX_SUBJECT_TITLE - 1]}…"

    headline = "Your picks this week"
    intro = "Chosen from what you viewed, added to your cart or bought on Convergeo."
    note = "Prices and stock can change before you order."
    why = 'You get this email because you switched on "Send me offers" in your account.'
    stop = "Stop offer emails"
    support = "Questions? Email support@vergeo5.com."
    text = "\n".join(
        [
            headline,
            "",
            intro,
            "",
            *(f"{_text_line(pick)}\n" for pick in picks),
            note,
            "",
            why,
            f"{stop}: {stop_url}",
            "",
            "Convergeo · shop at vergeo5.com",
            support,
        ]
    )
    small = '<p style="color:#666;font-size:12px">'
    html_body = (
        '<div style="font-family:DM Sans,Arial,sans-serif;color:#1a1a1a;max-width:560px">'
        f'<p style="font-size:18px;font-weight:700">{headline}</p><p>{intro}</p>'
        f'<ul style="padding:0;list-style:none">{"".join(pick_rows_html(picks))}</ul>'
        f"{small}{note}</p>"
        f"{small}{html.escape(why)}<br>"
        f'<a href="{html.escape(stop_url, quote=True)}" style="color:#666">{stop}</a></p>'
        f"{small}Convergeo · shop at vergeo5.com<br>{support}</p></div>"
    )
    return AlertEmail(
        subject=f"Picked for you: {first} and more",
        html_body=html_body,
        text=text,
        headers={
            "List-Unsubscribe": f"<{one_click_unsubscribe_url(token, MARKETING_UNSUBSCRIBE_PATH)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
