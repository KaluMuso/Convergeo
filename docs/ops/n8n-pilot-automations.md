# Pilot n8n automations (all imported INACTIVE)

King: build now, switched OFF until he says. WhatsApp and SMS are not live, so every
customer/vendor message below goes by **email** (Resend, existing streams). The stale-listing
alert and the three flagged vendor nudges (2b) also write an in-app bell row; the other
nudges are still email-only.
Nothing here sends to a real user until a workflow is activated AND, for customer-facing ones,
the API flag named in the table is on.

| #   | Automation                             | Workflow file                             | Schedule (Lusaka) | Reaches                                  | Extra gate                                                                                                                                                      |
| --- | -------------------------------------- | ----------------------------------------- | ----------------- | ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Payout prep report                     | `payout-prep-report.json`                 | 09:30 daily       | Slack #convergeo-reports                 | `OPS_REPORTS_SLACK_POST=true`                                                                                                                                   |
| 2   | Vendor onboarding nudge                | `vendor-onboarding-nudge.json`            | 08:00 daily       | vendor email                             | none (vendors only)                                                                                                                                             |
| 2b  | Vendor nudges: photos, stock, ID       | `vendor-onboarding-nudge.json` (branch 2) | 08:00 daily       | vendor email + in-app                    | one API flag per nudge, all default off: `vendor_nudge_add_photos`, `vendor_nudge_no_stock`, `vendor_nudge_finish_id`                                           |
| 3a  | Low-stock alert                        | `low-stock-alert.json` (existing)         | 09:00 daily       | vendor email                             | none                                                                                                                                                            |
| 3b  | Stale-listing alert                    | `stale-listing-alert.json`                | Mon 08:00         | vendor email + in-app; admin digest line | none                                                                                                                                                            |
| 4   | Review request, 1 day after completion | `review-request.json` (existing)          | every 4h          | customer email                           | none; only orders completed 24h to 7 days ago                                                                                                                   |
| 5   | Abandoned-checkout email               | `funnel-abandon.json` (existing sweeper)  | every 5 min       | customer email                           | API flag `abandoned_cart` (off on prod); email goes out `abandoned_checkout_delay_hours` (platform_config, default 24, max 168) after abandonment, for 24h only |
| 6   | Daily ops digest                       | `ops-digest-slack.json`                   | 07:30 daily       | Slack #convergeo-reports                 | `OPS_REPORTS_SLACK_POST=true`                                                                                                                                   |
| 7   | Unanswered Mobile Money prompt expiry  | `unanswered-prompt-cancel.json`           | every 10 min      | none (cancels orders)                    | see `n8n/unanswered-prompt-cancel-import-steps.md`; needs #1295 on prod                                                                                         |

## What changed in the API (needed by 2, 3b, 4, 5)

- Email copy and streams for `review_request`, `abandoned_cart_recovery`, `kyc_nudge`,
  `vendor_onboarding_nudge`, `stale_listing_alert`. They go by email whenever WhatsApp is not
  configured and obey marketing consent and quiet hours (21:00-07:00).
- Customers and vendors **without a phone number** are no longer skipped (before, email-only
  accounts never got these).
- Review request: only orders completed 24h to 7 days ago, never an order that already has a
  review, oldest first (the old query took 100 arbitrary completed orders and would have mailed
  the whole history on first activation).
- Low-stock alert now repeats at most once per listing per ISO week (before: once ever).
- Read-only report endpoints `GET /internal/n8n/reports/payout-prep` and `/ops-digest`
  (token `INTERNAL_N8N_TOKEN`; counts and amounts only, payout numbers as last 4 digits).

## Vendor nudges: add photos, no stock, finish your ID (2b)

Runs as a second branch of `vendor-onboarding-nudge.json`, calling
`POST /internal/n8n/vendor-nudges/tick`. Code: `services/api/app/services/notifications/vendor_nudges.py`.

| Nudge          | Flag (default off)        | Who gets it                                                                                                                              | Email subject                                      |
| -------------- | ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| Add photos     | `vendor_nudge_add_photos` | Active vendor with at least one active listing that has no photos of its own (or canonical photos while `shared_canonical_photos` is on) | Add photos so buyers can see what you sell         |
| No stock       | `vendor_nudge_no_stock`   | Active vendor with at least one active tracked listing at 0 stock ("N of your listings have no stock")                                   | N of your listings have no stock                   |
| Finish your ID | `vendor_nudge_finish_id`  | Vendor in `draft`/`pending_kyc`, 24h to 30 days old, with no ID submitted or the last one rejected more than 24h ago                     | Finish your ID check to start selling on Convergeo |

- **One per vendor per nudge type per 7 days.** The outbox is the nudge log: the dedupe key is
  `vendor_nudge_<type>:<vendor_id>-<YYYYMMDD>:email`. The UNIQUE key stops a second row the
  same day; the tick also skips any vendor with a row of that type dated in the last 6 days.
- **Email + in-app only.** Rows go on the `email` channel and the templates are email-only in
  the dispatcher, so WhatsApp/SMS never send them. The bell row links to Listings or
  Verification.
- **Consent.** Vendors whose owner switched email off are not queued at all. Marketing quiet
  hours (21:00-07:00) apply in the dispatcher.
- **Finish your ID replaces the onboarding `kyc` step** while its flag is on, so a vendor
  never gets both.
- **Limits.** At most 100 vendors per nudge type per run; the photo and stock checks look at
  the 1,000 oldest active listings per run (enough for the pilot).
- Copy is plain English, branded Convergeo. Email keys live in
  `packages/i18n/messages/<locale>/notifications.json` under `email.vendor_nudge_*`, in-app keys
  under `inApp.vendor.vendor_nudge_*`; bem/nya carry `⚠ ` + English until translated.
- **Preview:** `GET /internal/n8n/vendor-nudges` lists every candidate with `flag_enabled`,
  flags on or off, and enqueues nothing. The tick only queues types whose flag is on.
- **Turning one on:** `update feature_flags set enabled = true where flag = 'vendor_nudge_no_stock';`
  (insert the row first if it does not exist). With every flag off the tick returns
  `count: 0` and sends nothing, so the branch is safe to activate before any flag.

## Stale-listing alert: admin digest line (3b)

"Stale" means an active listing with no stock or price update for `stale_listing_days`
(default 30). Any edit to a listing, including a sale that moves stock, resets the clock.
The tick response now also carries `summary` (listings, shops, days) and `admin_digest_line`,
for example "Stale listings: 12 active listings in 4 shops with no stock or price update for
30+ days; 4 shops emailed this run." The daily ops digest (6) prints the same line without
the emailed count. Vendor email copy is now branded Convergeo and also lands in the bell.

## Import (per workflow)

1. Back up first on the prod host: `/usr/local/bin/vergeo5-n8n-backup`.
2. `docker exec -i vergeo5-n8n n8n import:workflow --input=-  < infra/n8n/<file>.json`
   It imports INACTIVE (`active: false`).
3. Open the workflow and replace `REPLACE_WITH_CREDENTIAL_ID`:
   - API nodes: existing credential "Vergeo5 Internal N8N" (header `X-Internal-Token`).
   - Slack node (1 and 6 only): create credential "Vergeo5 Slack Reports", type Header Auth,
     name `Authorization`, value `Bearer <bot token>`. The bot needs `chat:write` and must be
     a member of #convergeo-reports (C0CKP9EC3BQ). Override the channel with
     `OPS_REPORTS_SLACK_CHANNEL` if needed.
4. n8n env needs `API_URL`, `INTERNAL_N8N_TOKEN`; for 1 and 6 also `OPS_REPORTS_SLACK_POST`
   (leave unset or `false` for dry runs).

## Dry run (still inactive)

Click "Execute workflow". Reports (1, 6): with `OPS_REPORTS_SLACK_POST` not `true` the run stops at
"Slack Posting On?", so you can read the finished message text in the "Format" node output
and nothing is posted. Ticks (2, 3b, 4): a POST that enqueues rows, so a dry run on prod would email real
users. Dry-run these against **staging**, or on prod read the candidate list first with the
matching `GET` (`/internal/n8n/onboarding-nudges`, `/vendor-nudges`, `/stale-listings`, `/review-requests`, `/low-stock`),
which enqueues nothing.

## Activation (only on King's word) and rollback

Toggle Active; watch the first 2 executions (failures go to the Ops alert router). Rollback:
toggle Inactive. Queued outbox rows still send, so for a wrong batch also set the pending rows
to `cancelled` in `notification_outbox`.

## Before deploy and before first activation

1. **Old pending rows.** On prod, run
   `select template, status, count(*) from notification_outbox where template in ('review_request','abandoned_cart_recovery','kyc_nudge') and status in ('pending','failed') group by 1,2;`
   These templates had no email copy before; old rows would send once the new code is live. Cancel any stale ones first.
2. **Review request first run includes test orders.** The window is orders completed 1 to 7 days ago, so King's K10 and coupon test orders (and tester accounts) will get a review email. Preview with `GET /internal/n8n/review-requests` and cancel or exclude those before activating.
3. **Onboarding nudge:** preview with `GET /internal/n8n/onboarding-nudges`; it mails every pilot vendor stuck on a step. Preview the photo/stock/ID nudges with `GET /internal/n8n/vendor-nudges` before turning any `vendor_nudge_*` flag on, one flag at a time.
4. **Stale listing alert** repeats weekly by design (one per vendor per ISO week).
5. **Cron time zone:** cron hours are written in Lusaka local time because the workflow timezone is Africa/Lusaka (n8n reads the cron in that zone). After import, confirm the "next execution" shown in n8n matches the Lusaka time in the table.
6. **Slack reports on dry run:** leave `OPS_REPORTS_SLACK_POST` set to `false` (not unset), so the gate node evaluates cleanly.
7. Activation order: payout prep (dry run), ops digest, then vendor nudges after the GET previews. Customer-facing ones last.
8. When WhatsApp goes live, phone-less users still go by email for these templates (guarded in the dispatcher).
9. **Abandoned-checkout delay:** analytics still records abandonment immediately; the email waits `platform_config.abandoned_checkout_delay_hours` (default 24h) and only covers checkouts abandoned between `delay` and `delay + 24h` ago.
10. **Report limits:** payout prep lists at most 100 vendors and says "LIST TRUNCATED" if there are more. Stale-listing alerts take 100 vendors per run, skip vendors already alerted this ISO week, and rotate the start point weekly.
