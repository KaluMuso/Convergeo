---
name: pilot-test-pack
description: Short STAGING tests per role for Duet, run after each merge wave and before each prod deploy
---

# Convergeo pilot test pack (staging only)

**Run:** after every merge wave, and again before every prod deploy. Staging only. Never run these on prod; for prod use `scripts/ops/prod_smoke_pilot.sh` (read-only, no purchase).
**Test phone:** `0961111111` (= `+260961111111`). Use it for every shopper, rider and notification test. Never use a real customer or vendor number.
**Staging:** customer `https://customer.staging.vergeo5.com`, API `https://api.staging.vergeo5.com`. Use the staging QA logins from the host (never print or paste them).
**Pilot scope:** products only, shops, Cash on Delivery (cap K500) + Mobile Money, Lusaka delivery, payouts manual, clips/WhatsApp/events/services off.
**Pre-check (2 min):** read `feature_flags` on staging. Must match prod for: `courier_dispatch`, `pay_at_door` (off), `coupons` (off), `clips` (off here too if prod is off), `services_live`/`events_live` (off), `cod_unverified_contact_phone` + `checkout_unverified_contact_phone` (on). Note every difference in the report.

Result format per test: `ID PASS/FAIL` + one line of evidence (order id, screenshot name, or API status). A FAIL on any test marked **[BLOCKER]** stops the deploy.

## S - Shopper

- **S1 [BLOCKER] Browse + search.** Home, a category, search "phone", a product page load; prices show as K1,234.56; photo present; no console errors. Pass: all 200, no blank images.
- **S2 [BLOCKER] Cash on Delivery order.** Add a stock item under K500 to cart, checkout, delivery area in Lusaka, phone 0961111111, pick Cash on Delivery. Pass: order created, status `placed`, delivery fee matches the delivery zone, shop is told to call the number. Total must not exceed K500.
- **S3 [BLOCKER] Mobile Money order.** Same, but Mobile Money (Airtel/MTN sandbox number). Pass: prompt sent, payment confirmed by webhook, order moves to paid, escrow row shows "held". Unanswered prompt must expire (~30 min) and allow retry.
- **S4 Cart limits.** Cart over K1,000 refused with a plain message; a second open COD checkout on the same account is refused (one open COD rule).
- **S5 Options.** On a product with size/colour options, pick an option, order it. Pass: chosen option shown on cart, order and vendor order screen. (Skip + note if no staging product has option groups.)
- **S6 Email.** After S2/S3, check the staging inbox for the order email. Pass: arrives in 5 min, wording says email/in-app, never WhatsApp, brand "Convergeo".

## V - Shop (vendor)

- **V1 [BLOCKER] See and accept order.** Vendor app shows the S2 order, with "call the customer before sending" for COD. Accept it within the 24h window. Pass: status `confirmed`.
- **V2 Listing.** Create a draft listing with price, stock, 1 photo; it must NOT be visible or buyable in the shop until approved. Approve in admin, then it appears.
- **V3 Stock.** Stock hits 0 -> product shows sold out and cannot be carted.
- **V4 Plan limits.** Vendor with `vendor_plans` off on staging: can still list up to the default cap; no plan or trial screens break.

## R - Rider / delivery (run R1-R3 only if King confirms riders are in the pilot; otherwise run R0)

- **R0 Self-delivery.** Vendor marks the S2 order shipped, then delivered; customer confirms received. Pass: escrow/COD ledger balanced.
- **R1 Dispatch.** Needs flag `courier_dispatch` ON (staging only). Admin creates a dispatch for the order, assigns a courier. Pass: courier sees job; customer sees a 6-digit handover code only after pickup; vendor never sees the code.
- **R2 Handover.** Enter a wrong code 5 times: locked for 15 min. Enter the right code: delivered, COD cash recorded against the courier (cash cap K1,500).
- **R3 Failed delivery.** Mark failed after pickup: second attempt allowed once; a third is refused.
- Reset the flag to its original value afterwards. King decision 14 Dec: run R1-R3 on staging NOW with `courier_dispatch` ON; prod stays OFF until King says. Staging logins: Duet gets none; King signs in himself.

## A - Admin

- **A1 [BLOCKER] Admin loads.** Admin app opens behind Access; dashboard, orders, vendors, KYC, flags pages load with no 5xx.
- **A2 Order oversight.** Open the S2/S3 orders: payment, ledger and escrow figures agree (held = paid minus commission, nothing negative).
- **A3 Reconciliation.** Run the reconciliation job on staging (internal reconciliation tick). Pass: a report row is created, tile is green, no unexplained diff. Note: zero reports exist today, so this is the first real run.
- **A4 Delivery zones.** Zones list shows 3 zones and a fee for a Lusaka address; an address outside gets the fallback zone, not an error.
- **A5 Flags.** Change a harmless flag on staging, confirm it is audit-logged, set it back.

## F - Refund (money path: any code change here gets one Opus review)

- **F1 [BLOCKER] Refund to payer only.** Cancel/dispute the S3 order, issue a refund. Pass: refund goes to the same Mobile Money number that paid, amount exact, ledger balanced, a second refund attempt is refused (no double refund).
- **F2 Card/COD.** A COD order cancelled before delivery needs no money movement; a card refund parks for admin.
- **F3** Refund while `PAYOUTS_ENABLED` is off: record the actual behaviour (refused vs queued) in the report; do not change the setting.

## RV - Review

- **RV1 Verified only.** After S2 is delivered and confirmed: the customer can submit a rating and text once. A user with no delivered order cannot review (refused).
- **RV2 Reply + aggregate.** Vendor replies once; product rating aggregate updates after the aggregate job.
- **RV3 Abuse.** A second review on the same order is refused; contact details in text are masked.

## Q - Question (product Q&A / enquiry)

- **Q1 Ask.** Customer opens an enquiry on a product, sends a message. Pass: vendor is notified (email/in-app), thread visible to both only.
- **Q2 Masking.** A phone number or link in the message is masked/blocked; rate limit triggers on rapid sends.
- **Q3 Close.** Either party can close; no new messages after close.

## P - Payout (manual; nothing moves without King's word)

- **P1 [BLOCKER] Balance.** Completed S2/S3 orders show vendor balance = paid minus commission, released only after the 48h hold (use a staging order older than the hold, or the staging fast-forward fixture).
- **P2 Threshold.** Staging `payout_threshold_ngwee` is 30000 (K300): a balance below it is not queued; at or above it appears in admin as "ready, awaiting approval". Fee (K8.50) is shown to the vendor.
- **P3 Manual payout drill.** Follow the manual payout runbook against the Lenco sandbox with a test number only. Pass: one payout, ledger balanced, payout number matches the vendor's saved number, duplicate attempt refused.
- **P4 Off switch.** With `PAYOUTS_ENABLED` off, no payout is sent by any job.

## N - Notifications (outbox)

- **N1 [BLOCKER] Outbox drains.** After S2, `notification_outbox` rows for the order leave `pending` within 10 min (status `sent`, or a clear `failed` with a reason). Known issue 14 Dec: staging has 138 WhatsApp + 1 email rows stuck `pending`. If still stuck, record it, do not hide it.
- **N2 Fallback.** A WhatsApp row (provider not live) must fall back to email/in-app and not strand the customer without any message.
- **N3** SMS: expected to fail until Africa's Talking is live; record only.

## Report

One table: test ID, PASS/FAIL/SKIP, evidence. List flag differences found in the pre-check. Send FAILs to King as one line each; file each as a `qa-1` issue.
