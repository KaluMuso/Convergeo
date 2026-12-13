"""Email copy for the transactional notifications that used to have no email template.

While SMS and WhatsApp are off, email (plus the in-app bell) is the only channel that
reaches people. Every template here is branded Convergeo, mentions neither WhatsApp nor
"MoMo" (it says Mobile Money), and never carries a pickup PIN: the PIN is shown only
inside the signed-in order page.

Each entry is ``(stream_name, subject, html_body)``; ``email.py`` expands it into the
i18n-keyed registry shape. Placeholders are the ones ``render_email_html`` supplies.
"""

from __future__ import annotations

ORDERS = "orders"
PAYMENTS = "payments"
VENDORS = "vendors"

CATALOG: dict[str, tuple[str, str, str]] = {
    # --- Customer: order / support / events --------------------------------------
    "order_status_changed": (
        ORDERS,
        "Update on your Convergeo order {order_id}",
        "<p>Your order <strong>{order_id}</strong> is now: <strong>{status_label}</strong>.</p>"
        "<p>Open Convergeo and go to My orders for the details.</p>",
    ),
    "order_refund_required": (
        ORDERS,
        "A refund is being arranged for order {order_id}",
        "<p>The seller could not complete order <strong>{order_id}</strong>, so we are "
        "arranging your refund.</p>"
        "<p>It goes back to the Mobile Money number you paid with. "
        "Card payments are reviewed by our team first.</p>"
        "<p>You can follow progress under My orders in the Convergeo app.</p>",
    ),
    "rfq_reply": (
        ORDERS,
        "You have a new reply on Convergeo",
        "<p>A provider replied to your request.</p>"
        "<p>Open Convergeo and go to Quotes to read the message and answer.</p>",
    ),
    "rfq_expired": (
        ORDERS,
        "Your {category} request on Convergeo has expired",
        "<p>Nobody sent a quote for your {category} request before it closed.</p>"
        "<p>You can post it again from the Convergeo app at any time.</p>",
    ),
    "enquiry_reply": (
        ORDERS,
        "The seller replied to your question on Convergeo",
        "<p>The seller answered your question.</p>"
        "<p>Open Convergeo and go to Messages to read the reply.</p>",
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
        "We reviewed your report on Convergeo",
        "<p>Thank you for your report. Our team reviewed it and decided no action is needed.</p>"
        "<p>{note}</p>",
    ),
    # --- Vendor: orders / buyers --------------------------------------------------
    "rfq_opened": (
        ORDERS,
        "A customer sent you a request on Convergeo",
        "<p>A customer opened a request with you.</p>"
        "<p>Open the Convergeo vendor app and go to Requests to reply.</p>",
    ),
    "enquiry_opened": (
        ORDERS,
        "A customer asked you a question on Convergeo",
        "<p>A customer sent you a question about one of your listings.</p>"
        "<p>Open the Convergeo vendor app and go to Messages to answer. "
        "Quick replies help you win the sale.</p>",
    ),
    "return-vendor-action-required": (
        ORDERS,
        "A customer return needs your action",
        "<p>A customer started a return on one of your orders.</p>"
        "<p>Open the Convergeo vendor app and go to Returns to accept or respond.</p>",
    ),
    "low_stock_alert": (
        ORDERS,
        "Low stock: {product_title}",
        "<p>Your listing <strong>{product_title}</strong> is running low: "
        "<strong>{stock_qty}</strong> left.</p>"
        "<p>Update your stock in the Convergeo vendor app so customers can keep ordering.</p>",
    ),
    # --- Vendor: money -------------------------------------------------------------
    "payout_held": (
        PAYMENTS,
        "Your Convergeo payout is on hold",
        "<p>We are holding a payout of yours while we check your payout details.</p>"
        "<p>The name on your Mobile Money number must match your verified business name. "
        "Please check your payout number in the vendor app or contact support.</p>",
    ),
    "payout_method_changed": (
        PAYMENTS,
        "Your Convergeo payout number was changed",
        "<p>The Mobile Money payout number on your account was changed to the number ending "
        "<strong>{payout_last4}</strong>.</p>"
        "<p>For your safety, payouts to a new number wait until <strong>{hold_until}</strong>.</p>"
        "<p>If you did not make this change, contact support immediately.</p>",
    ),
    # --- Vendor: verification and account standing --------------------------------
    "kyc_under_review": (
        VENDORS,
        "Your Convergeo verification is being reviewed",
        "<p>We received your documents and our team is reviewing them now.</p>"
        "<p>We will email you as soon as there is a decision.</p>",
    ),
    "kyc_resubmit_requested": (
        VENDORS,
        "Please resend a document for your Convergeo verification",
        "<p>We need a clearer or additional document to finish your verification.</p>"
        "<p>Open the vendor app and go to Verification to upload it again.</p>",
    ),
    "kyc_suspended": (
        VENDORS,
        "Your Convergeo vendor account is suspended",
        "<p>Your vendor verification was suspended, so new orders and payouts are paused.</p>"
        "<p>Contact support to find out what is needed to restore your account.</p>",
    ),
    "kyc_revoked": (
        VENDORS,
        "Your Convergeo vendor verification was revoked",
        "<p>Your vendor verification was revoked.</p>"
        "<p>Contact support if you believe this is a mistake.</p>",
    ),
    "listing_unpublished": (
        VENDORS,
        "One of your Convergeo listings was unpublished",
        "<p>We unpublished one of your listings after a customer report.</p>"
        "<p>{note}</p>"
        "<p>Fix the issue in the vendor app and contact support to have it reviewed.</p>",
    ),
    "listing_removed": (
        VENDORS,
        "One of your Convergeo listings was removed",
        "<p>We removed one of your listings because it broke our marketplace rules.</p>"
        "<p>{note}</p>",
    ),
    "review_removed": (
        VENDORS,
        "A review on your Convergeo shop was removed",
        "<p>We removed a review on your shop because it broke our review rules.</p><p>{note}</p>",
    ),
    "vendor_warned": (
        VENDORS,
        "A warning about your Convergeo shop",
        "<p>We received a report about your shop: <strong>{reason}</strong>.</p>"
        "<p>{note}</p>"
        "<p>Please fix this soon. Repeated reports can lead to suspension.</p>",
    ),
    "vendor_suspended": (
        VENDORS,
        "Your Convergeo shop was suspended",
        "<p>Your shop was suspended after repeated reports: <strong>{reason}</strong>.</p>"
        "<p>{note}</p>"
        "<p>Contact support to discuss how to restore it.</p>",
    ),
    "clip_approved": (
        VENDORS,
        "Your Convergeo video clip is live",
        "<p>Your video clip was approved and is now live on Convergeo.</p>",
    ),
    "clip_rejected": (
        VENDORS,
        "Your Convergeo video clip was not approved",
        "<p>We could not approve your video clip.</p><p><strong>Reason:</strong> {reason}</p>"
        "<p>You can upload a new clip from the vendor app.</p>",
    ),
    "clip_taken_down": (
        VENDORS,
        "Your Convergeo video clip was taken down",
        "<p>We took down one of your video clips.</p><p><strong>Reason:</strong> {reason}</p>"
        "<p>Contact support if you want it reviewed.</p>",
    ),
    "intake_approved": (
        VENDORS,
        "Your product was added to Convergeo",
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
        "<p>Open Convergeo, go to My orders and leave a short review. "
        "It helps other buyers and the seller.</p>",
    ),
    "abandoned_cart_recovery": (
        ORDERS,
        "You left items waiting at checkout",
        "<p>Your checkout did not finish, so we released the items.</p>"
        "<p>Open Convergeo to pick up where you left off. "
        "Stock can run out, so do not wait too long.</p>",
    ),
    "kyc_nudge": (
        VENDORS,
        "Finish your Convergeo verification",
        "<p>Your vendor verification has been waiting for a while.</p>"
        "<p>Open the Convergeo vendor app and go to Verification to finish it. "
        "Reply to this email if you are stuck and we will help.</p>",
    ),
    "vendor_onboarding_nudge": (
        VENDORS,
        "Next step for {shop_name} on Convergeo",
        "<p>Welcome to Convergeo. Your next step for <strong>{shop_name}</strong>: "
        "<strong>{nudge_step}</strong></p>"
        "<p>Open the Convergeo vendor app to do it. Reply to this email if you need help.</p>",
    ),
    # Copy from here down is branded Convergeo and mirrored in
    # packages/i18n/messages/en/notifications.json under email.<template>.
    "stale_listing_alert": (
        VENDORS,
        "{stale_count} of your listings need a refresh",
        "<p>{stale_count} of your listings have had no stock or price update "
        "for {stale_days} days (for example: {stale_titles}).</p>"
        "<p>Open the Convergeo vendor app to check the price and stock, or pause what you "
        "no longer sell, so buyers see accurate listings.</p>",
    ),
    "vendor_nudge_add_photos": (
        VENDORS,
        "Add photos so buyers can see what you sell",
        "<p>{listing_count} of your listings on Convergeo {listing_verb} no photos "
        "(for example: {listing_titles}).</p>"
        "<p>Buyers rarely order without seeing the item. Open the Convergeo vendor app, "
        "go to Listings and add at least one clear photo to each.</p>",
    ),
    "vendor_nudge_no_stock": (
        VENDORS,
        "{listing_count} of your listings {listing_verb} no stock",
        "<p>{listing_count} of your listings on Convergeo {listing_verb} no stock, "
        "so buyers cannot order them (for example: {listing_titles}).</p>"
        "<p>Open the Convergeo vendor app, go to Listings and update the stock, "
        "or pause what you no longer sell.</p>",
    ),
    "vendor_nudge_finish_id": (
        VENDORS,
        "Finish your ID check to start selling",
        "<p>Your shop <strong>{shop_name}</strong> is almost ready, "
        "but your ID check is not finished.</p>"
        "<p>Open the Convergeo vendor app and go to Verification to add your ID. "
        "You can start selling once we approve it.</p>"
        "<p>Reply to this email if you are stuck and we will help.</p>",
    ),
}
