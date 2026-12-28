"""Price-drop and back-in-stock emails: facts read at send time, then the message itself.

The outbox row can be hours old (quiet hours hold it until 07:00), so the price, stock and
subscription are read again just before sending. If the alert is no longer true, or the
customer turned it off, nothing is sent.
"""

from __future__ import annotations

import html
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.core.site_url import public_site_url
from app.services.catalog_visibility import active_vendor_ids
from app.services.listings.availability import is_listing_available
from app.services.listings.demo import fetch_demo_listing_ids
from app.services.notifications.alert_unsubscribe import (
    is_alert_email,
    make_unsubscribe_token,
    one_click_unsubscribe_url,
    unsubscribe_page_url,
)
from app.services.payments.money import ngwee_to_major_str

FACTS_KEY = "alert_facts"
_LISTING_COLUMNS = (
    "id, vendor_id, product_id, title_override, price_ngwee, status, stock_mode, stock_qty, "
    "min_steps, moq, product_class, fulfilment_mode, vendor_capacity_per_week, wholesale"
)
_MAX_TITLE = 120
_MAX_SUBJECT_TITLE = 70


class AlertFactsUnavailable(Exception):
    """A temporary read failure: keep the row and retry, never drop the alert."""


@dataclass(frozen=True, slots=True)
class AlertEmail:
    subject: str
    html_body: str
    text: str
    headers: dict[str, str]


def alert_email_allowed(notif_prefs: Mapping[str, Any]) -> bool:
    """May this customer get the alert they asked for by email?

    Subscribing to the item is the request, so a preference that was never set counts as
    yes. Email switched off, or any value that is not a clear yes, means no.
    """
    value = notif_prefs.get("email")
    return value is None or value is True


def _first(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    return None


def _ngwee(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _in_stock(listing: dict[str, Any]) -> bool:
    return is_listing_available(
        str(listing.get("stock_mode") or "tracked"),
        listing.get("stock_qty"),
        min_steps=int(listing.get("min_steps") or 1),
        moq=int(listing.get("moq") or 1),
        product_class=str(listing.get("product_class") or "A"),
        fulfilment_mode=str(listing.get("fulfilment_mode") or "stocked"),
        vendor_capacity_per_week=listing.get("vendor_capacity_per_week"),
    )


def with_alert_facts(
    client: Any, template: str, payload: dict[str, Any], recipient_id: str
) -> dict[str, Any] | None:
    """Send-time copy of ``payload`` with the live facts, or ``None`` when it must not go."""
    try:
        alert_id = str(UUID(str(payload.get("alert_id"))))
    except ValueError:
        return None
    try:
        facts = _live_facts(client, template, payload, alert_id, recipient_id)
        if facts is None:
            return None
        ready = {**payload, FACTS_KEY: {**facts, "alert_id": alert_id}}
        if not ready.get("email"):
            # A failed lookup must retry, not count as "this customer has no email".
            user = getattr(client.auth.admin.get_user_by_id(recipient_id), "user", None)
            address = getattr(user, "email", None)
            if address:
                ready["email"] = address
    except Exception as exc:
        raise AlertFactsUnavailable from exc
    return ready


def _live_facts(
    client: Any, template: str, payload: dict[str, Any], alert_id: str, recipient_id: str
) -> dict[str, Any] | None:
    kind = template.removesuffix("_alert")
    subscription = _first(
        client.table("listing_alert_subscriptions")
        .select("id, listing_id, active, baseline_price_ngwee, target_price_ngwee")
        .eq("id", alert_id)
        .eq("user_id", recipient_id)
        .eq("kind", kind)
        .execute()
    )
    if subscription is None:
        return None  # unsubscribed, or not this customer's alert
    listing = _first(
        client.table("vendor_listings")
        .select(_LISTING_COLUMNS)
        .eq("id", str(subscription["listing_id"]))
        .execute()
    )
    facts = item_facts(client, listing) if listing else None
    if kind == "back_in_stock":
        if facts is None:
            # Sold out again before we could tell them: keep waiting for the next restock.
            client.table("listing_alert_subscriptions").update({"active": True}).eq(
                "id", alert_id
            ).execute()
        return facts
    previous = _ngwee(payload.get("previous_price_ngwee"))
    target = subscription.get("target_price_ngwee")
    bounced = facts is not None and (
        (previous is not None and facts["price_ngwee"] >= previous)
        or (target is not None and facts["price_ngwee"] > int(target))
    )
    if previous is not None and (facts is None or bounced):
        # Unavailable, or the price bounced back, before the email went: put the old price
        # back so a later drop is still announced. Only if no newer drop has moved it.
        client.table("listing_alert_subscriptions").update(
            {"baseline_price_ngwee": previous}
        ).eq("id", alert_id).eq("baseline_price_ngwee", payload.get("price_ngwee")).execute()
    if facts is None or previous is None or subscription.get("active") is not True:
        return None
    baseline = _ngwee(subscription.get("baseline_price_ngwee"))
    if baseline is not None and baseline < int(payload["price_ngwee"]):
        return None  # a newer drop has its own row: send one email, not two
    if bounced:
        return None  # the price went back up: there is no drop to announce
    return {**facts, "previous_price_ngwee": previous}


def record_announced_price(client: Any, send_payload: Mapping[str, Any]) -> None:
    """After a price-drop email: the price it announced is the new baseline."""
    facts = send_payload.get(FACTS_KEY)
    queued = _ngwee(send_payload.get("price_ngwee"))
    if not isinstance(facts, dict) or "previous_price_ngwee" not in facts or queued is None:
        return
    if facts["price_ngwee"] != queued:
        # Only while the baseline is still the queued price: never undo a newer update.
        client.table("listing_alert_subscriptions").update(
            {"baseline_price_ngwee": facts["price_ngwee"]}
        ).eq("id", facts["alert_id"]).eq("baseline_price_ngwee", queued).execute()


def reopen_alert(client: Any, template: str, payload: Mapping[str, Any]) -> None:
    """The email could not be sent for a passing reason: let a later tick try again."""
    table = client.table("listing_alert_subscriptions")
    alert_id = str(payload.get("alert_id"))
    if template == "back_in_stock_alert":
        table.update({"active": True}).eq("id", alert_id).execute()
        return
    previous = _ngwee(payload.get("previous_price_ngwee"))
    queued = _ngwee(payload.get("price_ngwee"))
    if previous is not None and queued is not None:
        table.update({"baseline_price_ngwee": previous}).eq("id", alert_id).eq(
            "baseline_price_ngwee", queued
        ).execute()


def hidden_listing_ids(client: Any, listings: list[dict[str, Any]]) -> set[str]:
    """Wholesale and demo offers: shoppers never see them, so no alert may quote their price."""
    wholesale = {str(row["id"]) for row in listings if row.get("wholesale")}
    return wholesale | fetch_demo_listing_ids(client, [str(row["id"]) for row in listings])


def item_facts(client: Any, listing: dict[str, Any]) -> dict[str, Any] | None:
    """Title, live price and link of an item a customer can buy now, else ``None``."""
    price = _ngwee(listing.get("price_ngwee"))
    vendor_id = str(listing.get("vendor_id") or "")
    if (
        price is None
        or listing.get("status") != "active"
        or not _in_stock(listing)
        or vendor_id not in active_vendor_ids(client, [vendor_id])
        or hidden_listing_ids(client, [listing])
    ):
        return None
    title = str(listing.get("title_override") or "")
    path = f"l/{listing['id']}"
    if listing.get("product_id"):
        product = _first(
            client.table("products")
            .select("id, name, slug")
            .eq("id", str(listing["product_id"]))
            .eq("status", "active")
            .execute()
        )
        if product is None or not product.get("slug"):
            return None
        title = title or str(product.get("name") or "")
        path = f"p/{product['slug']}?listing={listing['id']}"  # that shop's offer
    title = " ".join(title.split())
    if not title:
        return None
    return {
        "title": title[:_MAX_TITLE],
        "item_url": f"{public_site_url()}/en/{path}",
        "price_ngwee": price,
    }


def render_alert_email(template: str | None, payload: Mapping[str, Any]) -> AlertEmail | None:
    """The finished email, or ``None`` when alerts are off or the live facts are missing."""
    facts = payload.get(FACTS_KEY)
    if not is_alert_email(template) or not isinstance(facts, dict):
        return None
    title, url = str(facts["title"]), str(facts["item_url"])
    price = f"K{ngwee_to_major_str(facts['price_ngwee'])}"
    token = make_unsubscribe_token(str(facts["alert_id"]))
    stop_url = unsubscribe_page_url(token)
    short = title if len(title) <= _MAX_SUBJECT_TITLE else f"{title[: _MAX_SUBJECT_TITLE - 1]}…"

    if template == "price_drop_alert":
        previous = f"K{ngwee_to_major_str(facts['previous_price_ngwee'])}"
        subject = f"Price drop: {short} is now {price}"
        headline = "The price went down"
        lines = [("Now", price), ("Before", previous)]
        why = "You get this email because you asked for a price alert on this item."
    else:
        subject = f"Back in stock: {short}"
        headline = "Back in stock"
        lines = [("Price", price)]
        why = "You get this email because you asked us to tell you when this item is back in stock."
    note = "Prices and stock can change before you order."
    stop, view = "Turn off this alert", "View item"
    support = "Questions? Email support@vergeo5.com."

    text = "\n".join(
        [
            headline,
            "",
            title,
            *(f"{label}: {value}" for label, value in lines),
            "",
            f"{view}: {url}",
            note,
            "",
            why,
            f"{stop}: {stop_url}",
            "",
            "Convergeo · shop at vergeo5.com",
            support,
        ]
    )
    price_rows = "<br>".join(
        f"{label}: <strong>{value}</strong>" if label != "Before" else f"{label}: <s>{value}</s>"
        for label, value in lines
    )
    small = '<p style="color:#666;font-size:12px">'
    html_body = (
        '<div style="font-family:DM Sans,Arial,sans-serif;color:#1a1a1a;max-width:560px">'
        f'<p style="font-size:18px;font-weight:700">{headline}</p>'
        f"<p><strong>{html.escape(title)}</strong></p><p>{price_rows}</p>"
        f'<p><a href="{html.escape(url, quote=True)}" style="display:inline-block;'
        "padding:12px 20px;background:#111827;color:#ffffff;text-decoration:none;"
        f'font-weight:600;border-radius:6px">{view}</a></p>'
        f"{small}{note}</p>"
        f'{small}{why}<br><a href="{html.escape(stop_url, quote=True)}" '
        f'style="color:#666">{stop}</a></p>'
        f"{small}Convergeo · shop at vergeo5.com<br>{support}</p></div>"
    )
    return AlertEmail(
        subject=subject,
        html_body=html_body,
        text=text,
        headers={
            "List-Unsubscribe": f"<{one_click_unsubscribe_url(token)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
