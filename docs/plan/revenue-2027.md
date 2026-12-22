# Revenue plan 2027 (design only)

Written 22 December 2026. **Nothing here is approved or built.** It changes no price, flag, billing
rule, code or migration. Each price or allowance change needs King's word. Every part marked
**[MONEY: waits for Codex]** also needs a Codex review before it is built or switched on.

How to read it: **Today** is what the repository (and, where said, the production database) holds.
**Proposal** is a suggestion. **Assumption** is a number nobody has confirmed.

## 1. The short version

- At about K0.50 per broadcast message, today's allowances leave no margin on Starter and Business
  (minus K1 a month each) and on Enterprise Plus (K0), if a vendor uses the whole allowance.
- Proposal: 20 / 50 / 200 / 500 / 1,000 messages for the five paid plans, extras at K1 each.
- Nobody loses money today: there is no vendor broadcast sender and no plan billing.
- The `whatsapp_credits` extra is priced at K50 per 100 messages, which is exactly cost.

## 2. What exists today

| Area                    | State                                                                                                                                                                    | Where                                                                                                                          |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| Plans                   | `vendor_plans`: Free, Starter, Business, Chain, Enterprise, Enterprise Plus. Pro is inactive. Admin-editable.                                                            | `supabase/migrations/20261116110000_vendor_plans.sql`, `20261117000000_multi_branch_businesses.sql`                            |
| Plan limits             | Listing, shop and staff limits are enforced. Broadcasts, ad credit and payout speed are stored only.                                                                     | same migrations, `20261117020000_plan_limits_trials_extras.sql`                                                                |
| Trial                   | One month of Business entitlements for each business.                                                                                                                    | `20261117020000_plan_limits_trials_extras.sql`                                                                                 |
| Vendor view             | Plan picker. Upgrading means messaging the team.                                                                                                                         | `apps/vendor/app/[locale]/plan/_components/plan-picker.tsx`, `services/api/app/routers/vendor_plan.py`                         |
| Plan billing            | **Missing.** The gateway always refuses. `billing_status`, `paid_through` and `billing_reference` are never charged against.                                             | `services/api/app/services/vendor_plans/billing.py`                                                                            |
| Paid extras             | `vendor_extras` catalogue and requests (requested, quoted, approved, fulfilled, cancelled). **No money is collected.**                                                   | `20261117020000_plan_limits_trials_extras.sql`, `apps/vendor/app/[locale]/extras/`                                             |
| Ads                     | `ad_placements`: feed slot and hero carousel slide, labelled Sponsored. `paid_amount_ngwee` and `payment_reference` are record-only.                                     | `20261108100000_home_feed_sections.sql`, `services/api/app/routers/admin_home_feed.py`, `docs/plan/admin-merchandising-ads.md` |
| Search and category ads | **Missing.**                                                                                                                                                             | `docs/plan/admin-merchandising-ads.md` section 3                                                                               |
| Vendor broadcasts       | **Missing.** Customers can follow a shop (`vendor_follows`), but nothing sends a plan broadcast.                                                                         | `supabase/migrations/0083_vendor_follows.sql`                                                                                  |
| Event campaigns         | `event_campaigns` table (email, SMS, WhatsApp, share). No sender found.                                                                                                  | `20260813063754_event_strategy_completion_foundation.sql`                                                                      |
| Commission              | Electronics 5%, groceries 5%, supplies 3%, home 8%, default 8%, fashion 10%, services 12%, event tickets 5%, free events 0%. Per-vendor override for the founding offer. | `commission_rates` (`0008_config.sql`), D4, `admin_config.py`                                                                  |

Production, read on 22 December 2026: plan prices and allowances match the table below, flag
`vendor_plans` is **on**, `paid_tiers` is **off**, and there are no `ad_placements` rows.

Commission is the only revenue stream above that the platform collects automatically today.

## 3. Broadcast cost

Meta's official USD list-rate file, effective 1 October 2026, gives **US$0.0225** per marketing
message for Rest of Africa, the band that includes Zambia
([Meta pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)).
The page announces no USD change for this band on 1 January 2027. Meta reviews rates quarterly.

- **Assumption:** K22 per US$ (late December 2026 quotes ran from about K21.6 to K22.4). That gives
  **K0.495**, so King's K0.50 matches the current rate.
- **Assumption:** no VAT on Meta's invoice. If 16% VAT applies, the cost is about K0.58. Check the
  first Meta invoice.
- **Assumption:** every broadcast is a marketing template, is delivered, and the whole allowance is
  used. Unused allowance improves the margin.
- Margins are before turnover tax, payment collection fees and staff time.

## 4. Margin per plan

Plan prices are monthly. "Margin" is price less message cost.

| Plan            | Price  | Included today | Margin today | **Proposed included** | **Proposed margin** | With 15% annual discount | Same, at K0.58 |
| --------------- | ------ | -------------- | ------------ | --------------------- | ------------------- | ------------------------ | -------------- |
| Free            | K0     | 0              | K0           | 0                     | K0                  | n/a                      | K0             |
| Starter         | K49    | 100            | **-K1**      | **20**                | K39 (80%)           | K31.65                   | K37.40         |
| Business        | K249   | 500            | **-K1**      | **50**                | K224 (90%)          | K186.65                  | K220           |
| Chain           | K1,500 | 2,000          | K500         | **200**               | K1,400 (93%)        | K1,175                   | K1,384         |
| Enterprise      | K3,500 | 5,000          | K1,000       | **500**               | K3,250 (93%)        | K2,725                   | K3,210         |
| Enterprise Plus | K7,500 | 15,000         | **K0**       | **1,000**             | K7,000 (93%)        | K5,875                   | K6,920         |

At K0.58, today's allowances give: Starter -K9, Business -K41, Chain +K340, Enterprise +K600,
Enterprise Plus -K1,200.

King's five numbers map one to one onto the five paid plans. Free stays at 0.

**Included ad credit** is extra. It costs no cash, but it is ad space that cannot also be sold. At
face value, what is left of each price after messages and ad credit is:

| Plan            | Ad credit included | Left today | Left with proposed messages |
| --------------- | ------------------ | ---------- | --------------------------- |
| Starter         | K0                 | -K1        | K39                         |
| Business        | K100               | -K101      | K124                        |
| Chain           | K500               | K0         | K900                        |
| Enterprise      | K1,500             | -K500      | K1,750                      |
| Enterprise Plus | K4,000             | -K4,000    | K3,000                      |

### Extra messages

**Proposal:** K1 per message, sold in packs of 100 for K100 (cost about K50). Prepaid, never billed
after sending. **[MONEY: waits for Codex]**

This replaces K50 per 100 on `whatsapp_credits`.

### Before any broadcast is sent

- A follow is not consent. Each recipient needs a WhatsApp marketing opt-in, STOP must work, and
  the limits in `docs/plan/whatsapp-ecosystem.md` apply (1 a day and 3 a week per person).
- That document caps platform marketing at **US$15 a month**, about 660 messages. One Enterprise
  Plus allowance (1,000) is larger. Vendor broadcasts need their own budget and kill switch, funded
  by what vendors have paid.
- Proposal: allowances reset monthly and do not roll over.
- Proposal: a trial business gets the Starter allowance (20), not Business. Today's trial would
  carry 500 messages, about K250 of cost, for a shop paying nothing.

## 5. Other revenue streams

Every price below is a **proposal**. "Seed" means the price already in `vendor_extras`; production
marks all of these as placeholders except store design. Each charge is
**[MONEY: waits for Codex]**.

| Stream                  | Proposed price                                                                                    | Exists                                                     | Missing                                   |
| ----------------------- | ------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ----------------------------------------- |
| Featured spot: listing  | K10 per listing per day (seed), minimum 7 days                                                    | `sponsored_listings` extra, feed slot                      | Search and category placement, payment    |
| Brand banner: feed      | K150 per week (seed)                                                                              | `banner_ads` extra, `ad_placements`                        | Payment, category placement               |
| Brand banner: home hero | K500 per week (assumption)                                                                        | `carousel_slide`                                           | Payment                                   |
| Setup service           | K500 for a shop set-up with up to 10 products; store design K500 to K5,000; K25 per extra product | `store_design`, `product_photography` extras               | Payment; photographer cost is unknown     |
| Express delivery        | K30 on top of the zone fee (assumption); never covered by free delivery                           | Zone fees K30 / K45 / K65 (seed), same-day cut-off         | Express option, rider cost, checkout line |
| Faster payout           | K15 per on-request payout (assumption)                                                            | `instant_payout` extra at K5 (seed), `payout_speed` column | Request flow, charge, fee deduction       |
| Event extras            | Featured event K150 per week; messages K1 each; door set-up K500 (assumption)                     | `event_campaigns` table, 5% ticket commission              | Sender, featured placement, payment       |

Notes:

- **Faster payout:** a transfer costs K8.50, so the K5 seed price loses money when it causes an
  extra payout. K15 leaves K6.50. Normal payouts stay as they are (K300 threshold, within 24 hours).
- **Express delivery:** do not offer it until a rider price is agreed. The margin is unknown.
- **Featured spots:** plans already include 1 / 5 / 15 / 30 / 60 `featured_slots`. There is not
  enough placement space to honour the larger numbers. Define a slot before selling one.
- **Sponsored and banner extras:** their descriptions promise search and category placement, which
  does not exist. Vendors can request them today.

## 6. Build order (proposal)

1. Correct the allowances and extra prices and descriptions (admin edits, King's word).
2. Take payment for extras by hand against an approved request, with a record of each payment.
   **[MONEY: waits for Codex]**
3. Plan billing: a charge gateway behind `paid_tiers`, a guarded and audited state change,
   idempotent webhooks, receipts, and no charge during the trial. The seam is described in
   `billing.py`. **[MONEY: waits for Codex]**
4. Broadcast sender: consent, allowance counter, prepaid extra balance, spend cap, kill switch.
   The balance and pack sales are **[MONEY: waits for Codex]**.
5. Paid placements, then faster payouts and express delivery. **[MONEY: waits for Codex]**

No revenue forecast is given: there is not yet enough sales or upgrade data to base one on.

## 7. Decisions for King

1. Approve 20 / 50 / 200 / 500 / 1,000 included messages? (Recommended: yes.)
2. Approve K1 per extra message, sold as K100 per 100? (Recommended: yes.)
3. Trial allowance: 20 messages instead of 500? (Recommended: 20.)
4. Give vendor broadcasts a budget separate from the US$15 platform marketing cap?
   (Recommended: yes, prepaid only.)
5. Keep the included ad credit as it is? (Recommended: keep it until paid ads exist, then review.)
6. Use the section 5 prices as starting prices, including K15 for a faster payout?
7. This repository is public. Are you content for these margins to be visible in it?
