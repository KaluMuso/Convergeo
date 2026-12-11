from __future__ import annotations

from typing import Any

from app.services.notifications.dedupe import enqueue_outbox_row
from app.services.notifications.dispatcher import has_any_channel_enabled

EVENT_TYPE = "vendor_coach_weekly"
TEMPLATE = "vendor_coach_weekly"


def send_approved_coach_draft(
    client: Any,
    *,
    draft: dict[str, Any],
    profile: dict[str, Any],
) -> bool:
    """Enqueue email + in-app for one approved draft. Returns False when consent blocks send."""
    owner_id = str(draft.get("owner_user_id") or "")
    if not owner_id:
        return False
    notif_prefs = profile.get("notif_prefs")
    prefs = notif_prefs if isinstance(notif_prefs, dict) else {}
    if not has_any_channel_enabled(prefs):
        return False

    vendor_id = str(draft.get("vendor_id") or "")
    period_key = str(draft.get("period_key") or "")
    entity_id = f"{vendor_id}-{period_key}"
    shop_name = str((draft.get("stats") or {}).get("shop_name") or "your shop")
    payload = {
        "recipient_id": owner_id,
        "vendor_id": vendor_id,
        "shop_name": shop_name,
        "subject": str(draft.get("subject") or ""),
        "body_text": str(draft.get("body_text") or ""),
        "period_key": period_key,
        "locale": str(profile.get("locale") or "en"),
    }
    phone = profile.get("phone")
    if isinstance(phone, str) and phone.strip():
        payload["phone_e164"] = phone.strip()

    email_row = enqueue_outbox_row(
        client.client,
        event_type=EVENT_TYPE,
        entity_id=entity_id,
        channel="email",
        template=TEMPLATE,
        payload=payload,
    )
    if email_row is None:
        return False

    dedupe_key = f"vendor_coach_weekly:{entity_id}"
    try:
        client.client.table("in_app_notifications").insert(
            {
                "recipient_user_id": owner_id,
                "audience": "vendor",
                "type": TEMPLATE,
                "i18n_key": "notifications.inApp.vendor.vendor_coach_weekly",
                "params": {"shop_name": shop_name},
                "link_path": "/",
                "dedupe_key": dedupe_key,
            }
        ).execute()
    except Exception as exc:
        if getattr(exc, "code", None) != "23505":
            raise
    return True