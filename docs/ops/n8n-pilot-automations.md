# Pilot n8n automations (all imported INACTIVE)

King: build now, switched OFF until he says. WhatsApp and SMS are not live, so every
customer/vendor message below goes by **email** (Resend, existing streams). In-app bell rows
for these five nudges are not written yet (needs i18n keys; tracked as a Cursor task).
Nothing here sends to a real user until a workflow is activated AND, for customer-facing ones,
the API flag named in the table is on.

| #   | Automation                             | Workflow file                            | Schedule (Lusaka) | Reaches                  | Extra gate                                                                                                                                                      |
| --- | -------------------------------------- | ---------------------------------------- | ----------------- | ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | Payout prep report                     | `payout-prep-report.json`                | 09:30 daily       | Slack #convergeo-reports | `OPS_REPORTS_SLACK_POST=true`                                                                                                                                   |
| 2   | Vendor onboarding nudge                | `vendor-onboarding-nudge.json`           | 08:00 daily       | vendor email             | none (vendors only)                                                                                                                                             |
| 3a  | Low-stock alert                        | `low-stock-alert.json` (existing)        | 09:00 daily       | vendor email             | none                                                                                                                                                            |
| 3b  | Stale-listing alert                    | `stale-listing-alert.json`               | Mon 08:00         | vendor email             | none                                                                                                                                                            |
| 4   | Review request after completion        | `review-request.json` (existing)         | every 4h          | customer email           | `review_request_delay_hours` (platform_config, default 24); orders completed delay to 7 days ago                                                                |
| 5   | Abandoned-checkout email               | `funnel-abandon.json` (existing sweeper) | every 5 min       | customer email           | API flag `abandoned_cart` (off on prod); one email at `abandoned_checkout_delay_hours` (default 3) with marketing consent; deduped                             |
| 6   | Daily ops digest                       | `ops-digest-slack.json`                  | 07:30 daily       | Slack #ops               | `GET /internal/n8n/reports/ops-digest` (founder digest + 24h counts; `admin-digest.json` keeps `POST /internal/digest`); `OPS_DIGEST_SLACK_CHANNEL=#ops`; `OPS_REPORTS_SLACK_POST=true` |
| 7   | Unanswered Mobile Money prompt expiry  | `unanswered-prompt-cancel.json`          | every 10 min      | none (cancels orders)    | see `n8n/unanswered-prompt-cancel-import-steps.md`; needs #1295 on prod                                                                                         |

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
matching `GET` (`/internal/n8n/onboarding-nudges`, `/stale-listings`, `/review-requests`, `/low-stock`),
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
3. **Onboarding nudge:** preview with `GET /internal/n8n/onboarding-nudges`; it mails every pilot vendor stuck on a step.
4. **Stale listing alert** repeats weekly by design (one per vendor per ISO week).
5. **Cron time zone:** cron hours are written in Lusaka local time because the workflow timezone is Africa/Lusaka (n8n reads the cron in that zone). After import, confirm the "next execution" shown in n8n matches the Lusaka time in the table.
6. **Slack reports on dry run:** leave `OPS_REPORTS_SLACK_POST` set to `false` (not unset), so the gate node evaluates cleanly.
7. Activation order: payout prep (dry run), ops digest, then vendor nudges after the GET previews. Customer-facing ones last.
8. When WhatsApp goes live, phone-less users still go by email for these templates (guarded in the dispatcher).
9. **Abandoned-checkout delay:** analytics still records abandonment immediately; the email waits `platform_config.abandoned_checkout_delay_hours` (default 3h) and only covers checkouts abandoned in the following 1h window (one mail per checkout, deduped).
10. **Report limits:** payout prep lists at most 100 vendors and says "LIST TRUNCATED" if there are more. Stale-listing alerts take 100 vendors per run, skip vendors already alerted this ISO week, and rotate the start point weekly.
