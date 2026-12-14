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

| Area you named                                                                                                                                                                                                                                                             | Flag                                                             | Prod                          |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- | ----------------------------- |
| Door payments                                                                                                                                                                                                                                                              | `pay_at_door`                                                    | off                           |
| Points                                                                                                                                                                                                                                                                     | `loyalty_points`                                                 | off                           |
| Web push                                                                                                                                                                                                                                                                   | `web_push`                                                       | off                           |
| Courier partners / dispatch                                                                                                                                                                                                                                                | `courier_dispatch`                                               | off (stays off until you say) |
| WAHA product intake                                                                                                                                                                                                                                                        | `waha_vendor_intake`                                             | off                           |
| Events, incl. transfers, reschedules, event promo codes                                                                                                                                                                                                                    | `events_live`, `events_collaboration`, `event_organiser_advance` | off                           |
| Promo/vendor coupons                                                                                                                                                                                                                                                       | `coupons`                                                        | off                           |
| Also off: `services_live`, `bundles`, `business_offers`, `gift_orders`, `birthday_greetings`, `wallet`, `paid_tiers`, `clips`, `clips_comments`, `social_contacts`, `abandoned_cart`, `public_launch`, `shop_sticker_qr`, `zamtel_collections`, `whatsapp_opt_in_required` |                                                                  | off                           |

## B2. New flag, seeded OFF by migration 20261214180000 (PR #1556)

| Area                                                                                      | Flag                | Prod                                                                                                                                                      |
| ----------------------------------------------------------------------------------------- | ------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Public product questions (new questions wait for the shop or an admin to approve; masked) | `product_questions` | OFF when the migration lands. Fails closed: a missing row or a read error also means OFF. King turns it ON after the migration push and the staging check |

## C. No flag exists, cannot be turned off from admin today

| Area                      | How it is controlled now                                                                                                                                                                                                    |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ask Vergeo AI             | No on/off flag. Daily quotas (guest 3, free 10, premium 100) and a monthly cap `ai_monthly_cap_usd` = 15 in platform_config. Setting the cap to 0 should trip the built-in kill switch (`ai_quota_kill_switch`); NOT tested |
| Ads / flash deals         | No flag. Admin-created content only; none shows unless an admin creates one                                                                                                                                                 |
| Wishlist / saved searches | Always on, no flag                                                                                                                                                                                                          |
| Imports (import requests) | Always on, no flag                                                                                                                                                                                                          |
| Business buyers           | Always on, no flag (needs a user to apply)                                                                                                                                                                                  |
| Storefront collections    | Always on, no flag                                                                                                                                                                                                          |
| Bulk price changes        | Always on, no flag                                                                                                                                                                                                          |

To hide section C properly needs a small code PR adding flags. Not started; waiting for your word.

## D. Other differences

- `cod_unverified_contact_phone`: off on prod (on in staging). Flip only after Tuesday's deploy + a passing staging cash order.
- `payout_threshold_ngwee`: missing from prod platform_config (staging K300).
