"""Email copy for the transactional notifications that used to have no email template.

While SMS and WhatsApp are off, email (plus the in-app bell) is the only channel that
reaches people. Every template here is branded Convergeo, mentions neither WhatsApp nor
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
    """Item payload shape read by the rich order layout (ORDER_EMAILS_V2)."""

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
        # Also sent to cash-on-delivery orders, so no claim about money held (#1956).
        "lead": "Your order {order_id} is confirmed.",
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
    "order_placed": (
        ORDERS,
        "We have your Convergeo order {order_id}",
        "<p>We have your order <strong>{order_id}</strong>.</p>"
        "<p>The shop still has to accept it.</p>"
        "<p>You pay <strong>K{amount}</strong> {pay_when}.</p>",
    ),
    "order_status_changed": (
        ORDERS,
        "Update on your Convergeo order {order_id}",
        "<p>Your order <strong>{order_id}</strong> is now: <strong>{status_label}</strong>.</p>"
        "<p>Open Convergeo and go to My orders for the details.</p>",
    ),
    # Rendered for ``order_status_changed`` when the vendor moves the order to processing.
    "order_packed": (
        ORDERS,
        "Your Convergeo order {order_id} is being packed",
        "<p>Good news: your order <strong>{order_id}</strong> is being packed by the seller.</p>"
        "<p>We will email you again when it is ready for pickup or on its way. "
        "Track it any time in My orders at vergeo5.com.</p>",
    ),
    # Goods order marked delivered (ORDER_DELIVERED_EMAIL_ENABLED): the report deadline.
    "order_delivered_report": (
        ORDERS,
        "Your Convergeo order {order_id} was {delivered_word}",
        "<p>Your order <strong>{order_id}</strong> was {delivered_word}.</p>"
        "<p>If an item is faulty or not what you ordered, request a return "
        "<strong>{report_by}</strong>.</p>"
        "{return_links}"
        "<p>Sign in first. You need to add at least one photo.</p>"
        "<p>If you did not get this order, "
        '<a href="{report_url}">report a problem</a> straight away and choose '
        "<strong>Order not delivered</strong>.</p>"
        "<p>If everything is fine, you do not need to do anything.</p>",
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
        # Sent to whichever side did not write the reply, so the words depend on who reads it.
        "{rfq_reply_body}",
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
        "<p>Open the Convergeo vendor app and go to Quote requests to answer.</p>",
    ),
    "enquiry_opened": (
        ORDERS,
        "A customer asked you a question on Convergeo",
        "<p>A customer sent you a question about one of your listings.</p>"
        "<p>Open the Convergeo vendor app and go to Messages to answer. "
        "Quick replies help you win the sale.</p>",
    ),
    "product_question_asked": (
        ORDERS,
        "A customer asked about your product on Convergeo",
        "<p>A customer asked a question about one of your products.</p>"
        "<p>Open the Convergeo vendor app and go to Product Q&amp;A to answer it.</p>",
    ),
    "review_received": (
        ORDERS,
        "You have a new review on Convergeo",
        "<p>A customer left a review on your shop.</p>"
        "<p>Open the Convergeo vendor app and go to Reviews to read it and reply.</p>",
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
        "<p>Open the Convergeo vendor app and choose Fix your ID verification "
        "to send it again.</p>",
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
    "product_not_accepted": (
        VENDORS,
        "A product you added was not accepted on Convergeo",
        "<p>We did not accept the product <strong>{product_title}</strong> for the Convergeo "
        "catalogue, so your listing for it was removed. Customers can no longer see it.</p>"
        "<p>Reason: {note}</p>"
        "<p>If you can fix this, you can add the product again. If you are not sure, "
        "contact support.</p>",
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
    # Ops: sent to the admins who may confirm a cash order's phone (never the phone itself).
    "admin_cod_confirm_call": (
        ORDERS,
        "Cash order {order_id} needs a confirmation call",
        "<p>A new cash-on-delivery order <strong>{order_id}</strong> "
        "(<strong>K{amount}</strong>) needs a confirmation call before the shop can send it.</p>"
        "<p>Open the admin app, go to Orders, and look under "
        "\u201cCash orders waiting for a call\u201d. Call the customer, then press "
        "\u201cConfirmed by phone\u201d on the order.</p>",
    ),
    # Ops: a paid order was cancelled and its refund did not start; money is owed by hand.
    "admin_refund_owed": (
        ORDERS,
        "Refund owed: order {order_id} (K{amount})",
        "<p>A paid order was cancelled and its refund may not have started by itself.</p>"
        "<p>Order <strong>{order_id}</strong>: up to <strong>K{amount}</strong> may be owed "
        "back to the buyer. We promised the money back within 24 hours.</p>"
        "<p>Open the admin app, find the order, and check its refund and payout status "
        "first. Pay by hand only if no refund or payout exists for it. "
        "This email is sent once per order.</p>",
    ),
    # Ops: a shopper's report that needs a person (sent to the admins who handle support).
    "admin_order_support_request": (
        ORDERS,
        "Order {order_id}: shopper reported a problem",
        "<p>A shopper reported a problem on order <strong>{order_id}</strong>.</p>"
        "<p><strong>Type:</strong> {category}</p>"
        "<p><strong>What they wrote:</strong> {description_preview}</p>"
        "<p>Open the admin app, find the order, and contact the shopper from there. "
        "Their phone number is on the order, not in this email.</p>",
    ),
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
        "Your Convergeo verification is still being reviewed",
        "<p>You sent your vendor verification and we are still reviewing it.</p>"
        "<p>You do not need to do anything. If we need more from you, we will tell you "
        "in the Convergeo vendor app and by email. Reply to this email if you have a question.</p>",
    ),
    "vendor_onboarding_nudge": (
        VENDORS,
        "Next step for {shop_name} on Convergeo",
        "<p>Welcome to Convergeo. Your next step for <strong>{shop_name}</strong>: "
        "<strong>{nudge_step}</strong></p>"
        "<p>Open the Convergeo vendor app to do it. Reply to this email if you need help.</p>",
    ),
    "stale_listing_alert": (
        VENDORS,
        "{stale_count} of your Convergeo listings need a refresh",
        "<p>{stale_count} of your listings have not been updated for {stale_days} days "
        "(for example: {stale_titles}).</p>"
        "<p>Check the price and stock in the Convergeo vendor app, or pause listings "
        "you no longer sell, so customers see accurate information.</p>",
    ),
}
