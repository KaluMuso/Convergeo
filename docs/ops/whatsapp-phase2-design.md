---
name: whatsapp-phase2-design
description: Phase 2 design (no code): WhatsApp Flows, opt-in alerts, per-message costs, opt-in/out handling
---

# WhatsApp Phase 2 design (19 Dec 2026, design only)

Scope: one Convergeo number, Cloud API only (D35). WAHA stays limited to vendor intake and Channel posting. Everything below is flag-gated, default OFF, and goes through the existing outbox, with SMS then email fallback. Business verification is done; messaging limit 2,000 business-initiated conversations/day.

## 1. Cost per message type

Phone number ID for the Convergeo number is 1431282673411399 (not a secret). Meta bills per delivered template message (since July 2025). Rates are the figures in `whatsapp-cloud-api-setup.md` for the "Rest of Africa" band. **Re-check the live rate card before launch; these are planning numbers.**

| Type                          | Use here                                            | Price                          | Notes                                    |
| ----------------------------- | --------------------------------------------------- | ------------------------------ | ---------------------------------------- |
| Service (user messaged first) | Inbound replies, order-status answers, Flow replies | Free inside the 24h window     | Window reopens on every customer message |
| Utility template              | Order/refund/payout updates, return updates         | about $0.006                   | Free if sent inside an open 24h window   |
| Authentication                | OTP                                                 | about $0.006                   | Separate category, one-tap copy code     |
| Marketing template            | Back-in-stock, price drop, review request promos    | about $0.0225                  | About 4x utility; needs explicit opt-in  |
| Flow messages                 | Flows launched from a template or an open window    | Priced as the carrying message | No extra Flow fee                        |

Budget guide: 1,000 alerts/month costs about $22 as marketing or $6 as utility. A review request sent right after a delivery message can ride the open window for free only if the customer replied; otherwise it is marketing and needs explicit consent. Keep a monthly marketing cap in `platform_config` (suggest $15) with a kill switch, same pattern as the AI cap.

## 2. Opt-in and opt-out

Existing: `profiles.notif_prefs` (per channel booleans), `profiles.whatsapp_opt_in_at` (migration 20261212000000), STOP/START handled in `webhooks_whatsapp.py` with a confirmation outbox row.

Phase 2 additions (additive migration, one table):

- `whatsapp_alert_subscriptions(profile_id, kind, target_id, opted_in_at, opted_out_at, source)` with `kind` in `back_in_stock | price_drop | review_request`. RLS: owner read/write own rows, service role for sends.
- Opt-in only by an explicit action: tick box on the product page ("Message me on WhatsApp when it is back"), checkout tick (already stored with timestamp), or a Flow button. Never infer opt-in from a purchase for marketing kinds.
- Utility updates about an order the person placed need the existing WhatsApp opt-in, not a per-kind subscription.
- STOP (existing keywords) turns off all WhatsApp, including alerts. A per-kind `STOP PRICE` style keyword is not needed: every alert footer links to the account page toggle, and the template footer offers "Reply STOP".
- Frequency caps: max 1 marketing alert per person per day, 3 per week; quiet hours 20:00 to 07:00 Lusaka (queue, don't drop).
- Quality guard: if the number's quality rating drops to yellow, the sender pauses all marketing kinds automatically and alerts ops.
- Fallback rule: marketing alerts never fall back to SMS (cost and consent); they fall back to email only if the person opted into email.
- DPA: store source and timestamp, honour deletion, include in the data export.

## 3. WhatsApp Flows

Flows are Meta-hosted forms. The endpoint (`POST /webhooks/whatsapp/flows`, data-exchange mode) must decrypt requests with our RSA key and verify the signature. All three flows are small and 3G-friendly, English first, Bemba/Nyanja as translated screens.

**3.1 Return request (customer).**
Trigger: reply "return" from a verified phone, or button on the delivered message. Screens: pick order (last 5 delivered, within the return window) → pick item → reason (dropdown) → photo (optional, one image) → confirm. Result: creates a return through the existing returns state machine (`services/returns`), never a raw status update; customer gets a utility confirmation with the case number. Phone must match a verified profile, otherwise answer with a sign-in link. Money outcome stays in the existing refund path (Mobile Money number that paid; card refunds park).

**3.2 Delivery landmark.**
Trigger: `order_accepted` for Lusaka delivery orders missing a landmark, or "where do I find you" prompt from dispatch. Screens: landmark text + area dropdown + optional location pin (WhatsApp location message). Result: writes the landmark and GPS to the order's delivery address via a guarded endpoint (order must belong to the phone's profile and be pre-dispatch). Reduces failed first deliveries.

**3.3 Vendor interest and visit booking.**
Trigger: a prospect (from the lead portal or social) messages the number or taps a click-to-WhatsApp ad. Screens: business name, what they sell (categories), town, preferred visit day/time slot (next 7 days), contact name. Result: creates a lead row (lead portal pipeline) and a visit slot request for the onboarding team; admin confirms, and the prospect gets a utility confirmation. No KYC, prices or payout details are collected in a Flow.

Security for all Flows: sign every endpoint response, short-lived flow token bound to profile and flow kind, rate limit per phone, no PII in logs, idempotency key per submission.

## 4. Opt-in alerts

- **Back in stock:** subscription per product/variant; fired by the stock-change job when quantity goes from 0 to above 0; one message per subscription, then it is closed. Marketing category.
- **Price drop:** subscription per product with the price at subscription time; fire when the lowest live offer drops by at least 10 percent and K20; one alert per drop, 7-day cooldown. Marketing category. Never AI-generated prices.
- **Review request:** marketing category, always. Sent N days after `order_completed` for verified purchases only, and **only with explicit consent** (the `review_request` alert subscription plus a recorded WhatsApp opt-in timestamp). No consent, no send: it is never downgraded to a utility template to get around a missing opt-in. One reminder at most. Falls under the existing "verified-purchase reviews only" rule. The dispatcher enforces this (marketing fails closed: missing, null or malformed preference, missing opt-in timestamp or a failed lookup means no send).

## 5. Rollout order

1. Phase 1 (templates, OTP, inbound) live on staging with a test number to King only.
2. Alerts table + review request (lowest risk, verified purchases).
3. Back-in-stock, then price drop.
4. Flows in order: landmark, return request, vendor visit booking.

Each step is its own PR behind its own flag, with failure-path tests (rate limit, opt-out respected, unverified phone refused, duplicate delivery idempotent).

## 6. Decisions (King, 19 Dec 2026)

- Marketing monthly cap: **$15/month**, enforced in `platform_config` with a kill switch.
- Quiet hours: **20:00 to 07:00 Lusaka**; marketing alerts are queued, not dropped.
- Flows launch **English first**; Bemba/Nyanja screens follow after native review.
