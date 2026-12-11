# Vertical experiences — King decisions (2026-12-11)

Locked product defaults for the vertical / booking / classifieds wave. **Mockups:** Claude Design only — **no Mobbin references** in code, docs, or PRs.

## Build order

1. **V1** (`cursor/vertical-shell-v1`) and **V7** (`cursor/vertical-flags-v7`) merge first.
2. **V2–V6** run in parallel only after V1 is pushed.
3. All vertical flags stay **OFF on production** until King enables them.

## Classifieds (`cursor/classifieds-backend`)

- Sellers: **verified vendors only** (no individual NRC sellers).
- **Option B (2026-12-11):** no separate classified seller profile or per-listing phone field — contact uses the vendor shop **WhatsApp** (`vendors.whatsapp_msisdn`), already public on the shop page; public classified payloads use an opaque **`seller_handle`** only (no `vendor_id`, no phone).
- Phone: **hidden until the seller replies**; never in public browse/detail payloads.
- Listings: **free** (integer ngwee; no payments).
- Buyer CTAs: **Request viewing** + **Message seller** (enquiries).

## Booking (`cursor/booking-backend`)

- Salon booking **requests expire after 4 hours** (not 24h).
- **No payment**, **no deposits**, **no recurring lessons**.

## Supplies (`cursor/supplies-directory-actions`, D36)

- `/supplies` + detail: **hidden from non-verified business buyers** → **404** (not a teaser, no public **Request bulk price**).
- Verified buyers only see tier/calculator surfaces.

## V1 shell (`primaryAction`)

- Supplies routes must **404 before** `VerticalShell` renders for non-verified buyers.
- `primaryAction` must **not** emit `request_bulk_price` for unverified visitors (safe fallback: disabled coming-soon if called).
