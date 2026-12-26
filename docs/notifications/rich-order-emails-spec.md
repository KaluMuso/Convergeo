# Rich order status emails (AliExpress-style) — spec

Status: proposed 10 Dec 2026. Build is post-pilot unless noted (pilot is 18 Dec). Brand in all copy: **Convergeo**, shown as "shop at vergeo5.com".

## Goal

Every order status email carries a product photo, order number, delivery address and clear buttons (Track / View order / View item), shows the real discount where one exists, suggests related items, and carries schema.org markup so Gmail can show a tracking card.

## 1. Emails at every status

Existing events (`services/orders/events.py`, `EVENT_REGISTRY`) → template. Stream is always ORDERS (or PAYMENTS for payment) in `TEMPLATE_STREAMS` (`adapters/email.py`).

| King's stage             | Event / template                         | Today     | Change                                                                                                 |
| ------------------------ | ---------------------------------------- | --------- | ------------------------------------------------------------------------------------------------------ |
| Paid                     | `payment_received` (+ `payment_receipt`) | text only | rich layout                                                                                            |
| Accepted                 | `order_confirmed`                        | text only | rich layout                                                                                            |
| Packed                   | `order_processing`                       | silent    | NEW template `order_packed`, add to `EVENT_REGISTRY` and `TEMPLATE_STREAMS` (email-only, see WhatsApp) |
| Ready / out for delivery | `order_ready_pickup`, `order_shipped`    | text only | rich layout                                                                                            |
| Delivered                | `order_delivered`                        | text only | rich layout                                                                                            |

Shared payload additions (built once in `services/orders/events.py`, not per template):

- `items[]`: title, qty, `image_url` (Cloudinary, `f_auto,q_auto,w_160,h_160,c_fill`), `item_url`, `price_ngwee`, `compare_at_ngwee|null`.
- `address_label`: landmark + area text only (no phone, no GPS coordinates); pickup orders show the pickup point instead.
- `track_url`, `order_url`, `shop_name`.
- Missing image → neutral placeholder (never blocks sending). All values html-escaped; one email is capped at 5 items plus "and N more".

One shared HTML layout helper (`email_layout.py`) renders header (Convergeo wordmark), status line, item rows, address, three buttons, footer. Inline CSS, 600px, 360px-safe, no remote fonts, total HTML under 100KB (Gmail clips at 102KB). Buttons are bulletproof `<a>` links, with a plain-text fallback part. Subject lines keep the stream prefix.

WhatsApp: same events, templates only after Meta approval; `order_packed` stays in `EMAIL_ONLY_TEMPLATES` until then. Copy must not promise WhatsApp before it is live.

## 2. schema.org markup

Embed JSON-LD `<script type="application/ld+json">` in `order_confirmed`, `order_shipped`, `order_ready_pickup`, `order_delivered`:

- `Order` with `orderNumber`, `orderStatus` (`OrderProcessing`, `OrderInTransit`, `OrderPickupAvailable`, `OrderDelivered`), `merchant`, `acceptedOffer[]` (`Offer` + `itemOffered` with name/image/url, price in ZMW as a decimal string via `Decimal`), `orderDelivery` → `ParcelDelivery` (`trackingUrl`, `deliveryAddress` as `PostalAddress` with locality only, `expectedArrivalFrom/Until` only when a real estimate exists), `url`.
- Gmail honours markup only from senders registered with Google and passing SPF/DKIM/DMARC. Registration is a manual step by King (Google "Email Markup" registration form, send from orders@mail.vergeo5.com). Until then the markup is harmless; the visible Track button remains the fallback.
- Test: JSON-LD parses, validates against a small schema fixture, contains no phone number, and is absent for statuses without a mapping.

## 3. "You may also like"

- 4 to 6 items, ranked: same vendor + same category, then same category other vendors; exclude items in this order, out of stock, suspended or demo vendors, and pending-approval products (honours the cart gate in #1264).
- Computed server-side at send time with one bounded query (`limit 6`, indexed on category/vendor); on error or fewer than 4 results the block is omitted, never filled with random items.
- Shown on `order_confirmed` and `order_delivered` only (not on packed/shipped, to keep status mail focused). Not on cancelled or dispute mail.
- Links carry `utm_source=email&utm_medium=order&utm_campaign=<template>`.
- This is transactional recommendation content only; a personalised weekly picks email is a separate marketing flow (see section 5).

## 4. Real discount %

- Only from `listing.compare_at_ngwee` (DB check: `compare_at_ngwee > price_ngwee`). Percent = `floor((compare_at - price) * 100 / compare_at)` using integers. Show only when percent ≥ 5; otherwise show price alone.
- Show the price paid at order time (from the order item snapshot), and compare-at only if it was recorded on the order item; for "you may also like" use the live listing values. Never compute a "was" price from anything else, never round up, never show a percent without the struck-through compare-at beside it.
- Failure-path tests: null compare-at, compare-at ≤ price (bad data), 4% gap, huge values.
- Social posts reuse the same helper (`discount_percent(price, compare_at)`).

## Out of scope / constraints

- No changes to money movement, flags, migrations or Lenco. If order items lack a compare-at snapshot, a later additive migration is proposed separately (King's push list), and emails fall back to no discount until then.
- Brand copy switch to Convergeo is a separate copy-only Cursor task; new templates must already use Convergeo.
- Reply-To stays support@vergeo5.com; unsubscribe is not needed for transactional mail.

## 5. Later (tracked as post-pilot issues)

Weekly personalised picks (separate marketing opt-in + one-click unsubscribe, `List-Unsubscribe` + `List-Unsubscribe-Post`; built off by default, see `docs/ops/notification-inventory.md`); back-in-stock and price-drop alerts; DMARC to `p=quarantine` once reports confirm alignment, then BIMI.

DMARC record (King applies this himself in Cloudflare DNS, only after DMARC reports confirm that Resend and the Gmail "send as" address both align; until then keep `p=none`): host `_dmarc.vergeo5.com`, TXT `v=DMARC1; p=quarantine; pct=100; rua=mailto:dmarc@vergeo5.com; adkim=s; aspf=s`. Check the current record first and keep any existing `rua`; confirm Resend DKIM/SPF align (mail.vergeo5.com sends are aligned in strict mode only if the From domain matches, so use `adkim=r; aspf=r` if reports show failures). BIMI later needs `p=quarantine` or stricter, an SVG logo, and usually a VMC certificate.

## Build split (small PRs, in order)

1. **B1 (Sonnet, API)**: payload enrichment in `services/orders/events.py` (items, images, address, URLs, discount helper) + tests. No visible change.
2. **B2 (Cursor, email templates)**: shared layout helper + restyle the 6 existing templates (paid, accepted, ready, shipped, delivered, receipt) with Convergeo branding; snapshot tests; 360px render screenshots.
3. **B3 (Sonnet, API)**: `order_packed` template + event mapping + `TEMPLATE_STREAMS` + inventory/tests.
4. **B4 (Sonnet, API)**: JSON-LD builder + tests.
5. **B5 (Sonnet, API)**: "You may also like" query + block + tests.
6. **B6 (docs, King)**: Google Email Markup registration and DMARC change.
   Order: B1 → (B2, B3) → B4 → B5. All post-pilot-safe (no money/migration) but merge after the 18 Dec pilot unless King says otherwise.

## Go-live gate

- Nothing in B1-B5 reaches production before the pilot go/no-go (Thu 17 Dec 18:00 Lusaka) has passed; merge them one PR at a time after the 18 Dec pilot start, with a prod smoke between merges. Only a King-approved pre-pilot exception (for example the receipt email split) moves earlier.
- Each PR is checked before it merges: no money, migration or flag change; email copy says email or in-app, never WhatsApp, until WhatsApp is live; every template renders under 100KB and at 360px.
- B6 (Google Email Markup registration, then DMARC `p=quarantine` applied by King) only happens after the rich emails are live and the DMARC reports show Resend and the Gmail "send as" address both pass.
