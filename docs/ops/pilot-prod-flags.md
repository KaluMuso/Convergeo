---
name: prod-flags-off-list
description: Prod flags King should turn OFF for the pilot, read 14 Dec 2026 (read-only)
---

# Prod flags for the pilot (read from prod 14 Dec 2026, nothing changed)

## A. Real flag, ON on prod now: turn OFF

| Flag                     | Prod now | What it hides / stops                                                                                                                                           |
| ------------------------ | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `vendor_weekly_digest`   | ON       | Weekly digest message sent to every vendor (real messages to real users)                                                                                        |
| `business_home_events`   | ON       | Events section on a business's home page                                                                                                                        |
| `business_home_services` | ON       | Services section on a business's home page                                                                                                                      |
| `multi_branch`           | ON       | Vendors adding extra branches/locations                                                                                                                         |
| `vendor_plans`           | ON       | **KEEP ON (14 Dec check):** off removes the 20-listing free limit (only the KYC tier cap remains: 30 for tier 1, 9999 for tiers 2-3) and the trial plan benefit |
| `admin_ai_assist`        | ON       | Admin AI category/listing drafting. King's own ai-assist-on; leave unless you say so                                                                            |

Keep ON (not in your list, needed): `checkout_unverified_contact_phone`, `shared_canonical_photos`, `analytics_v2_collect`.

## B. Real flag, already OFF on prod: nothing to do

| Area you named                                                                                                                                                                                                                                                                                | Flag                                                             | Prod                          |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | ----------------------------- |
| Door payments                                                                                                                                                                                                                                                                                 | `pay_at_door`                                                    | off                           |
| Points                                                                                                                                                                                                                                                                                        | `loyalty_points`                                                 | off                           |
| Web push                                                                                                                                                                                                                                                                                      | `web_push`                                                       | off                           |
| Vendor app order alerts                                                                                                                                                                                                                                                                       | `vendor_order_push`                                              | off                           |
| Courier partners / dispatch                                                                                                                                                                                                                                                                   | `courier_dispatch`                                               | off (stays off until you say) |
| WAHA product intake                                                                                                                                                                                                                                                                           | `waha_vendor_intake`                                             | off                           |
| Events, incl. transfers, reschedules, event promo codes                                                                                                                                                                                                                                       | `events_live`, `events_collaboration`, `event_organiser_advance` | off                           |
| Promo/vendor coupons                                                                                                                                                                                                                                                                          | `coupons`                                                        | off                           |
| Also off: `services_live`, `bundles`, `business_offers`, `gift_orders`, `birthday_greetings`, `wallet`, `paid_tiers`, `clips`, `clips_comments`, `social_contacts`, `wholesale_buyer`, `abandoned_cart`, `public_launch`, `shop_sticker_qr`, `zamtel_collections`, `whatsapp_opt_in_required` |                                                                  | off                           |

## B2. New flag, seeded OFF by migration 20261214180000 (PR #1556)

| Area                                                                                      | Flag                | Prod                                                                                                                                                      |
| ----------------------------------------------------------------------------------------- | ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Public product questions (new questions wait for the shop or an admin to approve; masked) | `product_questions` | OFF when the migration lands. Fails closed: a missing row or a read error also means OFF. King turns it ON after the migration push and the staging check |

## C. Pilot-hide flags (migration `20261214200000_pilot_hide_feature_flags.sql`)

All seed **enabled=true** — prod unchanged until King flips one **OFF** in admin.

| Flag                 | What it hides when OFF                                                                                                          |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `ask_vergeo`         | Ask Vergeo API, FAB, `/ask`, bottom-nav Ask; search **Save search**; PDP **Notify me** (back-in-stock) and **Price drop alert** |
| `ads_flash_deals`    | `GET /deals`, flash_deal home merch slots; **home-feed `ad_slot` sections** (merch placements on the feed)                      |
| `wishlist`           | `GET/PUT /account/wishlist`, wishlist nav + page                                                                                |
| `vendor_imports`     | CSV import + sourcing import-request API; vendor import UI                                                                      |
| `business_buyers`    | `GET/POST /business/*`, account Business tab                                                                                    |
| `vendor_collections` | `GET/POST /vendor/collections/*`                                                                                                |
| `vendor_bulk_price`  | `POST /vendor/listings/bulk-price/*`                                                                                            |

API: missing row or read error ⇒ feature stays **ON** (logged). Web reads `GET /public/config/pilot-hide` (fail-open).

## D. Other differences

- `cod_unverified_contact_phone`: off on prod (on in staging). Flip only after Tuesday's deploy + a passing staging cash order.
- `payout_threshold_ngwee`: missing from prod platform_config (staging K300).
- `wholesale_buyer` (fail-CLOSED, seeded off by `20261220120000`): turns on `/supplies` browse + detail
  (tier prices, minimum order) and wholesale MOQ/tier pricing in the existing cart and checkout, for
  **verified business buyers only** (`business_buyers.status = verified`, applied for at
  Account > Business). Everyone else stays on retail pricing and wholesale listings stay unavailable to
  them (D36). Flag off = exactly the old behaviour. No new payment path. Rollback: flip the flag off.
  Needs the `business_buyers` pilot-hide flag on so buyers can apply. Staging test: flip on, verify a
  QA customer in admin, add the seeded wholesale carton at MOQ and at a tier quantity, check cart and
  checkout totals match the tier price, then flip off.
