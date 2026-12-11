from __future__ import annotations

from app.services.vendor_coach.stats import VendorCoachStats

BRAND = "Convergeo"

_FORBIDDEN_SUBSTRINGS = (
    "kyc",
    "payout",
    "price",
    "ngwee",
    "kwacha",
    "zmw",
    "commission",
    "refund",
)


def _has_coaching_signal(stats: VendorCoachStats) -> bool:
    return bool(
        stats.listings_without_photos
        or stats.out_of_stock_listings
        or stats.slow_response_orders
        or stats.pending_orders
        or (stats.top_viewed_product_title and stats.top_viewed_product_views)
    )


def render_coach_message(*, shop_name: str, stats: VendorCoachStats) -> tuple[str, str] | None:
    """Deterministic English coach copy. Returns (subject, body) or None when nothing to say."""
    if not _has_coaching_signal(stats):
        return None

    safe_name = shop_name.strip() or "your shop"
    lines: list[str] = [
        f"Hi {safe_name},",
        "",
        f"Your {BRAND} shop check-in for this week:",
        "",
    ]

    if stats.listings_without_photos:
        n = stats.listings_without_photos
        noun = "listing" if n == 1 else "listings"
        lines.append(
            f"• {n} {noun} could use a photo — buyers often skip items they cannot see."
        )
    if stats.out_of_stock_listings:
        n = stats.out_of_stock_listings
        noun = "listing" if n == 1 else "listings"
        lines.append(
            f"• {n} {noun} show out of stock — update quantities or pause them "
            "so buyers are not disappointed."
        )
    if stats.slow_response_orders:
        n = stats.slow_response_orders
        noun = "order" if n == 1 else "orders"
        lines.append(
            f"• {n} {noun} still need your confirmation — "
            "replying quickly helps buyers trust your shop."
        )
    if stats.pending_orders:
        n = stats.pending_orders
        noun = "order" if n == 1 else "orders"
        lines.append(f"• {n} {noun} waiting on you in the vendor app — check Orders when you can.")
    if stats.top_viewed_product_title and stats.top_viewed_product_views:
        title = stats.top_viewed_product_title.strip()[:120] or "your top item"
        lines.append(
            f"• Most viewed this week: \"{title}\" — "
            "make sure the listing is complete and in stock."
        )

    lines.extend(
        [
            "",
            f"Open the {BRAND} vendor app to tidy these up. Reply to this email if you need help.",
            "",
            f"— {BRAND}",
        ]
    )
    body = "\n".join(lines)
    subject = f"Your weekly {BRAND} shop tips"
    _assert_safe_copy(subject, body)
    return subject, body


def assert_coach_copy_safe(text: str) -> None:
    lowered = text.lower()
    for token in _FORBIDDEN_SUBSTRINGS:
        if token in lowered:
            raise ValueError(f"coach copy must not mention {token}")


def _assert_safe_copy(subject: str, body: str) -> None:
    assert_coach_copy_safe(subject)
    assert_coach_copy_safe(body)