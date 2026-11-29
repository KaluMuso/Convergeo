# Staging end-to-end test: bundles and offers (flag `bundles`)

Purpose: before King switches `bundles` on in production, prove on staging that a vendor can create each
offer type, a customer can check out, and that the order lines, discount, commission and a cancel/refund
are exact. Staging only. Production flag, `bundles_max_discount_pct` and payouts are not touched.

## Constraints on the current staging box

| Constraint | Effect on the test |
| --- | --- |
| Staging runs an old API image. `GET https://api.staging.vergeo5.com/openapi.json` (read-only probe, 29 Nov) lists `/vendor/offers`, `/vendor/offers/preview`, `/offers/listing/{id}`, `/cart/tickets`, `/services/{id}/book`. So the product, event and buy-N-pay-M offer code is there. | Tests A to D below can run on the current image. |
| The old image does not have the service-bundle change (`offer_id` on `/services/{id}/book`, service items in bundles). | Test E (service bundles) cannot run until staging is redeployed with this PR. |
| Staging payments are OFF until King confirms the staging Lenco key is a sandbox key. | Only cash on delivery (COD, at most K500 per order) and unpaid flows. No mobile money or card. |
| Staging cannot be redeployed now (host memory guard). | No new image. Prod containers stay untouched and the guard is not bypassed. |
| The `bundles` flag on staging is a database row (`feature_flags.bundles`). It is not readable without an authenticated session. | Step 0 confirms it. Turn it on in staging only. |
| Staging logins are protected configuration (`E2E_CUSTOMER_EMAIL_PASSWORD`, `E2E_VENDOR_EMAIL_PASSWORD`). Nobody in this thread holds them. | A vendor session and a customer session must be provided by King or the merge thread. No account is created or reset. |

## Step 0: preconditions (read only)

1. `GET /healthz` is 200 (it was on 29 Nov).
2. Signed in as the staging vendor, `GET /vendor/offers`: a 404 `offers.disabled` means the flag is off. Ask King (or the merge thread) to set `feature_flags.bundles = true` on the **staging** project only.
3. `GET /admin/offers` as an admin shows `max_discount_pct`. Leave it as it is.
4. Pick cheap fixtures so a COD order stays at or below K500 (50,000 ngwee): two products at about K100 and K60, one event with a K50 ticket type, all owned by the same staging vendor.

## Tests that can run on the current image

For every test: vendor creates the offer with `POST /vendor/offers`, calls `POST /vendor/offers/preview` first to
record the expected numbers, then the customer runs cart, checkout, COD order. After the order, the checks below
are made on `GET /account/orders/{id}` (customer) and `GET /vendor/orders/{id}` (vendor).

| # | Offer | Setup | Expected |
| --- | --- | --- | --- |
| A | Bundle, fixed price, two products | Anchor K100 + add-on K60, bundle price K130 | Order lines sum to exactly K130. Discount K30 is split pro rata across both lines. Each line has `offer_id`, `list_unit_price_ngwee`, `offer_discount_ngwee`. |
| B | Bundle, percent off add-ons, product + event ticket | Product K100 anchor, ticket K50 add-on, 20% off | Ticket line is discounted K10, product line at list. The ticket order and the goods order each carry `offer_id`. Per-customer limit counts one redemption, not two. |
| C | Buy 3 pay 2 | Three units of one product at K40 | Cheapest unit is free: lines sum to K80. |
| D | Buy 1 get 1 free (gift) | Trigger product + reward product, gift stock 5 | Gift line has unit price 0 and a reference value. Gift stock reserved goes to 1. |

Checks on each order (same for A to D):

1. **Order lines.** Sum of `qty * unit_price_ngwee` over all lines equals the checkout subtotal, to the ngwee.
2. **Discount.** Sum of `offer_discount_ngwee` equals `list total - paid total`. Changing the offer afterwards (price or percent) does not change the stored order.
3. **Commission.** The order's `commission_snapshot` lines add up to the paid total (discounted unit prices), not the list total. Commission amount = snapshot total at the category rate.
4. **Cap.** An offer above `max_discount_pct` is refused at creation (422 `offers.discount_too_large`).
5. **Cancel before dispatch.** Vendor `POST /vendor/orders/{id}/reject` (or the customer cancels): order goes to cancelled and test D's gift reservation is released exactly once (`gift_stock_reserved` back to 0). Redeeming the same offer again works because a cancelled order frees the per-customer redemption.
6. **Refund (COD).** COD has no money to return before collection. Refund maths are checked with the money tests below, not live.

## Test E: bundles that contain a service (needs the new image)

Cannot run on staging today. Sequence once staging has this change:

1. Vendor makes a bookable service (fixed booking price K60) and a bundle: anchor product K40 + add-on service K60, fixed price K80.
2. Customer puts the product in the cart. `POST /services/{id}/book` with `offer_id`, then pays the deposit (a booking only discounts the set once paid, so this needs the payment rail). Expect: `total_job_ngwee` 48,000 (the service's pro-rata share), `offer_discount_ngwee` 12,000, commission 12% of 48,000.
3. Customer checks out the cart (409 `offers.service_booking_unpaid` if the deposit is not paid): product line is 32,000. 48,000 + 32,000 = 80,000, the bundle price.
4. Second checkout using the same booking is refused (409 `offers.service_booking_used`). Booking the service again before the first is used is refused (409 `offers.service_booking_pending`).
5. A customer or vendor cancelling or refunding the service order after the set is placed is refused (409 `offers.service_booking_in_use`); cancel the set order first. An admin cancel or a resolved dispute is not blocked, so the customer's money is never stranded: it is audit-logged (`offers.service_booking_override`) and the set keeps its discount as the vendor's cost.
6. Because the deposit must be paid, Test E also needs the Lenco sandbox confirmed. Until then only the booking price, commission and the guards on the unpaid booking can be checked.

## What cannot be tested on staging today, and why

| Not testable | Why | What stands in for it |
| --- | --- | --- |
| Service bundle on staging (Test E) | Old image has no service-bundle code, and redeploy is blocked by the host memory guard | 16 new tests on real Postgres 16 in this PR (booking, commission on the paid amount, one-booking-per-set guard, order placement) plus about 40 unit and API tests |
| Paid flows: mobile money, card, escrow release, commission ledger posting | Staging payments are off until the staging Lenco key is confirmed as sandbox | `tests/test_service_escrow.py` and the money DB-trigger CI job, which already cover escrow and the single-count commission |
| Refund of a paid bundle order | Needs a paid order | Refund maths read the stored (discounted) `unit_price_ngwee`, so a refund can never exceed what was paid. Covered by `tests/test_refund_cumulative_cap.py`, `tests/test_refunds.py` and the bundle assertions in the new DB tests |
| Returns lane for a bundle service line | Same | New guard `returns.offer_service_not_returnable` has unit tests |
| Production flag behaviour | Production flag stays off and is King's decision | None |

## Safety

- Staging project only. `bundles` is never set on production from this plan.
- No payouts, no real-user messages, no account creation or reset.
- Delete the test offers and cancel the test orders afterwards (offers: `DELETE /vendor/offers/{id}` or archive).
