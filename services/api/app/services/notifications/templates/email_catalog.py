"""Email copy for the transactional notifications that used to have no email template.

While SMS and WhatsApp are off, email (plus the in-app bell) is the only channel that
reaches people. Every template here is branded Vergeo5, mentions neither WhatsApp nor
"MoMo" (it says Mobile Money), and never carries a pickup PIN: the PIN is shown only
inside the signed-in order page.

Each entry is ``(stream_name, subject, html_body)``; ``email.py`` expands it into the
i18n-keyed registry shape. Placeholders are the ones ``render_email_html`` supplies.
"""

from __future__ import annotations

from typing import TypedDict

ORDERS = "orders"
PAYMENTS = "payments"
VENDORS = "vendors"


class RichOrderItem(TypedDict, total=False):
    """Optional B1 payload shape for AliExpress-style order emails (stubs until B1 merges)."""

    title: str
    qty: int
    unit_price_ngwee: int
    price_ngwee: int
    image_url: str
    item_url: str
    discount_percent: int
    compare_at_ngwee: int


# Status headline + lead for the shared rich layout (Convergeo body; subjects unchanged).
RICH_ORDER_COPY: dict[str, dict[str, str]] = {
    "payment_received": {
        "status": "Payment received",
        "lead": (
            "We received your payment for order {order_id}. "
            "Funds are held safely by Convergeo until delivery."
        ),
    },
    "order_confirmed": {
        "status": "Order confirmed",
        "lead": (
            "Your order {order_id} is confirmed. "
            "Your money is held safely by Convergeo until delivery."
        ),
    },
    "order_packed": {
        "status": "Being packed",
        "lead": "The seller is packing your order {order_id}.",
    },
    "order_ready_pickup": {
        "status": "Ready for pickup",
        "lead": (
            "Order {order_id} is ready to collect. For your safety we never put your pickup PIN "
            "in email — open Convergeo, go to My orders, and show your PIN or QR to the seller."
        ),
    },
    "order_shipped": {
        "status": "On its way",
        "lead": "Your order {order_id} is on its way.",
    },
    "order_delivered": {
        "status": "Delivered",
        "lead": "Order {order_id} was delivered. Thank you for shopping with Convergeo.",
    },
    "order_receipt": {
        "status": "Order receipt",
        "lead": "Here is your receipt for order {order_id}.",
    },
}

RICH_ORDER_LABELS: dict[str, str] = {
    "delivery": "Delivery address",
    "track": "Track order",
    "view_order": "View order",
    "view_item": "View item",
    "and_more": "and {count} more",
    "qty": "Qty {qty}",
    "order_total": "Order total",
    "footer": "Convergeo · shop at vergeo5.com",
}

CATALOG: dict[str, tuple[str, str, str]] = {
    # --- Customer: order / support / events --------------------------------------
    "order_status_changed": (
        ORDERS,
        "Update on your Vergeo5 order {order_id}",
        "<p>Your order <strong>{order_id}</strong> is now: <strong>{status_label}</strong>.</p>"
        "<p>Open Vergeo5 and go to My orders for the details.</p>",
    ),
    "order_refund_required": (
        ORDERS,
        "A refund is being arranged for order {order_id}",
        "<p>The seller could not complete order <strong>{order_id}</strong>, so we are "
        "arranging your refund.</p>"
        "<p>It goes back to the Mobile Money number you paid with. "
        "Card payments are reviewed by our team first.</p>"
        "<p>You can follow progress under My orders in the Vergeo5 app.</p>",
    ),
    "rfq_reply": (
        ORDERS,
        "You have a new reply on Vergeo5",
        "<p>A provider replied to your request.</p>"
        "<p>Open Vergeo5 and go to Quotes to read the message and answer.</p>",
    ),
    "rfq_expired": (
        ORDERS,
        "Your {category} request on Vergeo5 has expired",
        "<p>Nobody sent a quote for your {category} request before it closed.</p>"
        "<p>You can post it again from the Vergeo5 app at any time.</p>",
    ),
    "enquiry_reply": (
        ORDERS,
        "The seller replied to your question on Vergeo5",
        "<p>The seller answered your question.</p>"
        "<p>Open Vergeo5 and go to Messages to read the reply.</p>",
    ),
    "event_cancelled": (
        ORDERS,
        "{event_title} has been cancelled",
        "<p>We are sorry: <strong>{event_title}</strong> ({event_date}) has been cancelled.</p>"
        "<p>{refund_detail}</p>",
    ),
    "event_schedule_changed": (
        ORDERS,
        "{event_title} has a new date or time",
        "<p>The schedule for <strong>{event_title}</strong> changed.</p>"
        "<p><strong>New date:</strong> {event_date}<br>"
        "<strong>Venue:</strong> {venue}</p>"
        "<p>Your ticket is still valid. If this no longer suits you, contact support.</p>",
    ),
    "flag_dismissed": (
        ORDERS,
        "We reviewed your report on Vergeo5",
        "<p>Thank you for your report. Our team reviewed it and decided no action is needed.</p>"
        "<p>{note}</p>",
    ),
    # --- Vendor: orders / buyers --------------------------------------------------
    "rfq_opened": (
        ORDERS,
        "A customer sent you a request on Vergeo5",
        "<p>A customer opened a request with you.</p>"
        "<p>Open the Vergeo5 vendor app and go to Requests to reply.</p>",
    ),
    "enquiry_opened": (
        ORDERS,
        "A customer asked you a question on Vergeo5",
        "<p>A customer sent you a question about one of your listings.</p>"
        "<p>Open the Vergeo5 vendor app and go to Messages to answer. "
        "Quick replies help you win the sale.</p>",
    ),
    "return-vendor-action-required": (
        ORDERS,
        "A customer return needs your action",
        "<p>A customer started a return on one of your orders.</p>"
        "<p>Open the Vergeo5 vendor app and go to Returns to accept or respond.</p>",
    ),
    "low_stock_alert": (
        ORDERS,
        "Low stock: {product_title}",
        "<p>Your listing <strong>{product_title}</strong> is running low: "
        "<strong>{stock_qty}</strong> left.</p>"
        "<p>Update your stock in the Vergeo5 vendor app so customers can keep ordering.</p>",
    ),
    # --- Vendor: money -------------------------------------------------------------
    "payout_held": (
        PAYMENTS,
        "Your Vergeo5 payout is on hold",
        "<p>We are holding a payout of yours while we check your payout details.</p>"
        "<p>The name on your Mobile Money number must match your verified business name. "
        "Please check your payout number in the vendor app or contact support.</p>",
    ),
    "payout_method_changed": (
        PAYMENTS,
        "Your Vergeo5 payout number was changed",
        "<p>The Mobile Money payout number on your account was changed to the number ending "
        "<strong>{payout_last4}</strong>.</p>"
        "<p>For your safety, payouts to a new number wait until <strong>{hold_until}</strong>.</p>"
        "<p>If you did not make this change, contact support immediately.</p>",
    ),
    # --- Vendor: verification and account standing --------------------------------
    "kyc_under_review": (
        VENDORS,
        "Your Vergeo5 verification is being reviewed",
        "<p>We received your documents and our team is reviewing them now.</p>"
        "<p>We will email you as soon as there is a decision.</p>",
    ),
    "kyc_resubmit_requested": (
        VENDORS,
        "Please resend a document for your Vergeo5 verification",
        "<p>We need a clearer or additional document to finish your verification.</p>"
        "<p>Open the vendor app and go to Verification to upload it again.</p>",
    ),
    "kyc_suspended": (
        VENDORS,
        "Your Vergeo5 vendor account is suspended",
        "<p>Your vendor verification was suspended, so new orders and payouts are paused.</p>"
        "<p>Contact support to find out what is needed to restore your account.</p>",
    ),
    "kyc_revoked": (
        VENDORS,
        "Your Vergeo5 vendor verification was revoked",
        "<p>Your vendor verification was revoked.</p>"
        "<p>Contact support if you believe this is a mistake.</p>",
    ),
    "listing_unpublished": (
        VENDORS,
        "One of your Vergeo5 listings was unpublished",
        "<p>We unpublished one of your listings after a customer report.</p>"
        "<p>{note}</p>"
        "<p>Fix the issue in the vendor app and contact support to have it reviewed.</p>",
    ),
    "listing_removed": (
        VENDORS,
        "One of your Vergeo5 listings was removed",
        "<p>We removed one of your listings because it broke our marketplace rules.</p>"
        "<p>{note}</p>",
    ),
    "review_removed": (
        VENDORS,
        "A review on your Vergeo5 shop was removed",
        "<p>We removed a review on your shop because it broke our review rules.</p><p>{note}</p>",
    ),
    "vendor_warned": (
        VENDORS,
        "A warning about your Vergeo5 shop",
        "<p>We received a report about your shop: <strong>{reason}</strong>.</p>"
        "<p>{note}</p>"
        "<p>Please fix this soon. Repeated reports can lead to suspension.</p>",
    ),
    "vendor_suspended": (
        VENDORS,
        "Your Vergeo5 shop was suspended",
        "<p>Your shop was suspended after repeated reports: <strong>{reason}</strong>.</p>"
        "<p>{note}</p>"
        "<p>Contact support to discuss how to restore it.</p>",
    ),
    "clip_approved": (
        VENDORS,
        "Your Vergeo5 video clip is live",
        "<p>Your video clip was approved and is now live on Vergeo5.</p>",
    ),
    "clip_rejected": (
        VENDORS,
        "Your Vergeo5 video clip was not approved",
        "<p>We could not approve your video clip.</p><p><strong>Reason:</strong> {reason}</p>"
        "<p>You can upload a new clip from the vendor app.</p>",
    ),
    "clip_taken_down": (
        VENDORS,
        "Your Vergeo5 video clip was taken down",
        "<p>We took down one of your video clips.</p><p><strong>Reason:</strong> {reason}</p>"
        "<p>Contact support if you want it reviewed.</p>",
    ),
    "intake_approved": (
        VENDORS,
        "Your product was added to Vergeo5",
        "<p>Your product submission was approved and your listing is ready.</p>",
    ),
    "intake_changes_requested": (
        VENDORS,
        "We need a few changes to your product",
        "<p>Your product submission needs a few changes before it can go live.</p>"
        "<p><strong>What to fix:</strong> {reason}</p>",
    ),
    "intake_rejected": (
        VENDORS,
        "Your product submission was not accepted",
        "<p>We could not accept your product submission.</p>"
        "<p><strong>Reason:</strong> {reason}</p>",
    ),
    # --- Pilot nudges (email only while WhatsApp/SMS are off; marketing consent applies) --
    "review_request": (
        ORDERS,
        "How was your order from {shop_name}?",
        "<p>Your order from <strong>{shop_name}</strong> was completed.</p>"
        "<p>Open Vergeo5, go to My orders and leave a short review. "
        "It helps other buyers and the seller.</p>",
    ),
    "abandoned_cart_recovery": (
        ORDERS,
        "You left items waiting at checkout",
        "<p>Your checkout did not finish, so we released the items.</p>"
        "<p>Open Vergeo5 to pick up where you left off. "
        "Stock can run out, so do not wait too long.</p>",
    ),
    "kyc_nudge": (
        VENDORS,
        "Finish your Vergeo5 verification",
        "<p>Your vendor verification has been waiting for a while.</p>"
        "<p>Open the Vergeo5 vendor app and go to Verification to finish it. "
        "Reply to this email if you are stuck and we will help.</p>",
    ),
    "vendor_onboarding_nudge": (
        VENDORS,
        "Next step for {shop_name} on Vergeo5",
        "<p>Welcome to Vergeo5. Your next step for <strong>{shop_name}</strong>: "
        "<strong>{nudge_step}</strong></p>"
        "<p>Open the Vergeo5 vendor app to do it. Reply to this email if you need help.</p>",
    ),
    "stale_listing_alert": (
        VENDORS,
        "{stale_count} of your Vergeo5 listings need a refresh",
        "<p>{stale_count} of your listings have not been updated for {stale_days} days "
        "(for example: {stale_titles}).</p>"
        "<p>Check the price and stock in the Vergeo5 vendor app, or pause what you no longer sell, "
        "so customers see accurate listings.</p>",
    ),
}
