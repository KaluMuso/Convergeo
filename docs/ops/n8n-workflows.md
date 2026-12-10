# n8n workflow registry

Complete registry of every operational n8n workflow for Vergeo5. **Operational logic stays in
the API** — scheduled ticks call internal-token endpoints. The inactive Auth OTP
transport draft has its separate contract and gates below. Most operational nudges
enqueue rows to `notification_outbox` and rely on the **Notification Dispatch Tick**
workflow (`notification-dispatch.json`) to deliver via WhatsApp → SMS → email. The
founder digest (`admin-digest.json`) is the exception: it reads read-only aggregates
and delivers directly to the founder's WhatsApp.

> **This file is the single source of truth for `infra/n8n/*.json`.** Owned by
> **M13-P11** (finalized registry + import/export procedure). Every JSON in
> `infra/n8n/` MUST appear in the [Registry](#registry) table below — a completeness
> test (`services/api/tests/test_n8n_registry.py`) fails CI if a workflow is
> undocumented. When you add a workflow file, add its row here in the same PR.

## Security

- Internal API ticks use `X-Internal-Token` from n8n credentials / `$env` — **never**
  inline secrets in JSON exports. The inactive OTP draft has separate webhook,
  replay-database, and send-only WAHA credential references. Its HMAC secret slot
  is deliberately empty pending a supported, owner-reviewed secret binding.
- Internal tokens are per-concern: `INTERNAL_N8N_TOKEN` (M14 operational nudges),
  `INTERNAL_DIGEST_TOKEN` (founder digest), plus the per-job tokens used by earlier
  ticks (e.g. `INTERNAL_ORDER_JOBS_TOKEN`, `INTERNAL_TICKETS_ISSUE_TOKEN`,
  `INTERNAL_EVENT_REFUND_JOBS_TOKEN`). Set each on the API and mirror it in n8n `$env`.
- Founder recipients use `$env` (`FOUNDER_WHATSAPP_TO` / `FOUNDER_WHATSAPP_E164`,
  `WHATSAPP_CLOUD_API_URL`, `WHATSAPP_CLOUD_API_TOKEN`) — never in workflow JSON.
- Uptime webhook auth uses `$env.UPTIME_WEBHOOK_SECRET` + header `X-Uptime-Secret`
  (constant-time compare in workflow Code node). See `infra/uptimerobot.md`.
- Money ticks page the founder on workflow error with metadata only (no payment
  refs / PII). `payouts.json` deliberately makes each money-moving HTTP request
  **once**: an automatic n8n replay after an ambiguous timeout could duplicate a
  provider transfer, while `/internal/payouts/retry` already re-queries provider
  status and applies application-level backoff before any re-send. Other existing
  status/idempotent money ticks retain their documented 3×/5s transport retry.
  Shared, **deduplicated** handler:
  `money-workflow-error-alert.json` — link it as each workflow's `settings.errorWorkflow`.
  It collapses repeats of the same failure to one page per `ALERT_DEDUPE_WINDOW_MINUTES`
  (default 15); `backup.json` dedupes its own alerts via `BACKUP_ALERT_DEDUPE_MINUTES`
  (default 360). Both use n8n `$getWorkflowStaticData` — no external store, no secrets.
  Full review: `docs/ops/n8n-backup-and-alerts.md`.

## Registry

Every `infra/n8n/*.json` is listed below. Scheduled ticks use `scheduleTrigger`;
the OTP draft uses an authenticated webhook. All default **inactive** and require
their own documented activation gates.

| Workflow file                     | Trigger                                                      | API endpoint                                                                         | Purpose                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Owner                  |
| --------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------- |
| `admin-digest.json`               | Daily 06:00 UTC                                              | `POST /internal/digest`                                                              | Founder daily digest: GMV, orders, payouts due, reconciliation, KYC queue, flags → WhatsApp                                                                                                                                                                                                                                                                                                                                                                         | M13-P11                |
| `vendor-weekly-digest.json`       | Monday 08:00 Africa/Lusaka (inactive)                        | `POST /internal/vendor-digest/weekly`                                                | Weekly seller digest (flag `vendor_weekly_digest`): orders, sales, top item, new followers, pending actions, next payout → outbox (WhatsApp `vendor_weekly_digest`, then in-app). Skips vendors with no activity; idempotent per vendor-week.                                                                                                                                                                                                                       | E3                     |
| `points-sweep.json`               | Daily 03:15 Africa/Lusaka (inactive)                         | `POST /internal/points/sweep`                                                        | Convergeo Points tick (flag `loyalty_points`): earn past the return window, reverse refunds, 12-month expiry. Idempotent.                                                                                                                                                                                                                                                                                                                                           | A1                     |
| `daily-summary.json`              | Daily 06:05 UTC                                              | `POST /internal/sweepers/daily-summary`                                              | Push daily GMV, order count, and new-user count to `N8N_WEBHOOK_URL` for downstream n8n automations                                                                                                                                                                                                                                                                                                                                                                 | sweepers               |
| `notification-dispatch.json`      | Every 1m                                                     | `POST /internal/dispatch/tick` + `POST /internal/dispatch/web-push-tick`             | Drain `notification_outbox` → WhatsApp → SMS → email                                                                                                                                                                                                                                                                                                                                                                                                                | M14-P01                |
| `dispatch-stale-alert.json`       | Every 15m                                                    | `POST /internal/n8n/dispatch-stale/tick`                                             | Courier dispatch v1: alert founder (operator channel `FOUNDER_WHATSAPP_E164`, template `dispatch_stale_alert`) when a dispatch stays `requested` > 45 min (`platform_config.dispatch_stale_minutes`) without courier acceptance; one alert per dispatch (outbox dedupe). No-op while flag `courier_dispatch` is off                                                                                                                                                 | courier-dispatch-v1    |
| `logistics-sla-watch.json`        | Every 10m                                                    | `POST /internal/logistics/sla-watch/tick`                                            | Logistics phase 1: ops alerts (to `LOGISTICS_ALERT_WHATSAPP_E164`, comma list; falls back to `FOUNDER_WHATSAPP_E164`) for courier jobs `accepted` > 45 min or `picked_up` > 120 min and vendors not confirming `placed` orders within 2 h; customer `order_delivered` / `order_cancelled` messages. Timers in `platform_config`; one message per item per state (outbox dedupe). Changes no state or money                                                          | logistics-phase-1      |
| `kyc-nudge.json`                  | Every 6h                                                     | `POST /internal/n8n/kyc-stalled/tick`                                                | Nudge vendor applicants stalled 48h+ in pending KYC                                                                                                                                                                                                                                                                                                                                                                                                                 | M14-P06                |
| `payout-failure-alert.json`       | Every 1h                                                     | `POST /internal/n8n/payout-failures/tick`                                            | Alert founder of failed payouts (+ retry + error-page on tick failure)                                                                                                                                                                                                                                                                                                                                                                                              | M14-P06 / VD-P06       |
| `money-workflow-error-alert.json` | Error Trigger                                                | WhatsApp Cloud API (direct)                                                          | Shared, **deduplicated** metadata-only founder failure page — `errorWorkflow` target for money ticks + backup. See `docs/ops/n8n-backup-and-alerts.md`                                                                                                                                                                                                                                                                                                              | VD-P06                 |
| `low-stock-alert.json`            | Daily 07:00 UTC                                              | `POST /internal/n8n/low-stock/tick`                                                  | Alert vendor owners of low-stock listings                                                                                                                                                                                                                                                                                                                                                                                                                           | M14-P06                |
| `preferred-badge-recompute.json`  | Daily 00:00 UTC                                              | `POST /internal/n8n/preferred-badge/tick`                                            | Recompute D9 preferred-seller badges (inactive until founder activates; ≥20 completed orders, ≥4.5★, dispute <2%, cancel <5%)                                                                                                                                                                                                                                                                                                                                       | D9 / TRUST-OPS         |
| `review-request.json`             | Every 4h                                                     | `POST /internal/n8n/review-requests/tick`                                            | Request customer reviews +24h post-completion                                                                                                                                                                                                                                                                                                                                                                                                                       | M14-P06                |
| `abandoned-cart.json`             | Every 2h                                                     | `POST /internal/n8n/abandoned-carts/tick`                                            | Nudge customers with abandoned carts (flag-gated)                                                                                                                                                                                                                                                                                                                                                                                                                   | M14-P06                |
| `vendor-onboarding-nudge.json` | Daily 08:00 Africa/Lusaka (inactive) | `POST /internal/n8n/onboarding-nudges/tick` | Email nudge for vendors 1-30 days old stuck on one step (verification, payout number, first listing). One email per vendor per step. Marketing consent applies. | pilot-automations |
| `stale-listing-alert.json` | Mondays 08:00 Africa/Lusaka (inactive) | `POST /internal/n8n/stale-listings/tick` | Weekly email to vendors with active listings untouched for 30 days (`platform_config.stale_listing_days`). One per vendor per ISO week. | pilot-automations |
| `payout-prep-report.json` | Daily 09:30 Africa/Lusaka (inactive) | `GET /internal/n8n/reports/payout-prep` | Read-only Slack report to #convergeo-reports: who is ready for payout, holds, payouts switch state. Pays nothing. Posts only when `OPS_REPORTS_SLACK_POST=true`. | pilot-automations |
| `ops-digest-slack.json` | Daily 07:30 Africa/Lusaka (inactive) | `GET /internal/n8n/reports/ops-digest` | Read-only daily ops digest to Slack #convergeo-reports: 24h orders, signups, GMV, KYC queue, notification failures. Counts only. Posts only when `OPS_REPORTS_SLACK_POST=true`. | pilot-automations |
| `order-jobs.json`                 | Every 1h                                                     | `POST /internal/order-jobs/{auto-confirm,auto-release}`                              | Auto-confirm delivered orders + auto-release escrow                                                                                                                                                                                                                                                                                                                                                                                                                 | M09-P10                |
| `unpaid-order-cancel.json`        | Every 10 min (was 1h; pay-later window is 2h)                | `POST /internal/order-jobs/cancel-unpaid`                                            | Cancels PLACED prepaid (non-COD) orders unpaid after `platform_config.unpaid_order_window_minutes` (default 120; legacy `unpaid_order_cancel_hours` is ignored); skips orders with a successful or in-flight payment; sends the in-app "Order cancelled — payment not received" notice. Uses the existing credential/token of `order-jobs.json`. Inactive until imported | -                      |
| `unpaid-order-reminder.json`      | Every 10 min                                                 | `POST /internal/order-jobs/remind-unpaid`                                            | In-app reminder about 30 min before an unpaid prepaid order is auto-cancelled (once per order, deduped). In-app only: no email/WhatsApp. Same credential/token as `order-jobs.json`. Not yet built: build OFF, King activates | -                      |
| `unanswered-prompt-cancel.json`   | Every 10 min                                                 | `POST /internal/order-jobs/cancel-unanswered`                                        | Closes (does not cancel the order) a Mobile Money attempt that has had no answer for 30 min, ONLY after Lenco confirms nothing was collected (Lenco unreachable or collected = skipped). The order stays "Awaiting payment" until the pay-later window ends; a late approval of the closed prompt is refunded by the late-collection path. Uses the credential/token of `order-jobs.json`. Inactive until imported                                                                                                                         | -                      |
| `payment-sweeper.json`            | Every 5m                                                     | `POST /internal/payment-sweeper/tick`                                                | Reconcile in-flight Lenco payment statuses (+ retry + error-page)                                                                                                                                                                                                                                                                                                                                                                                                   | M08-P04 / VD-P06       |
| `webhook-drain.json`              | Every 1m                                                     | `POST /internal/reconciliation/webhook-drain-tick`                                   | Apply stored Lenco webhooks to payment state (MoMo confirmation fast path; inactive until founder binds error workflow)                                                                                                                                                                                                                                                                                                                                             | M08-P07 / T54          |
| `door-poll.json`                  | Every 2m                                                     | `POST /internal/reconciliation/door-poll-tick`                                       | Re-query open pay-at-door mobile-money prompts after lost network/webhook gaps                                                                                                                                                                                                                                                                                                                                                                                      | M08-P07 / T54          |
| `payouts.json`                    | Every 15m                                                    | `POST /internal/payouts/{retry,tick}`                                                | Re-query pending payouts before batching newly eligible vendors; no automatic HTTP replay; non-zero dead-letter/failure counts deliberately fail the workflow for the shared metadata-only error page. Inactive until F4 + F9b sandbox proof                                                                                                                                                                                                                        | M08 / VD-P06           |
| `release-job.json`                | Every 1h                                                     | `POST /internal/release-job/tick`                                                    | Sweep escrow holds older than 48h with no open dispute (+ payout queue + error-page)                                                                                                                                                                                                                                                                                                                                                                                | M08-P08 / VD-P06       |
| `reconciliation.json`             | Every 30m + daily 05:00                                      | `POST /internal/reconciliation/{poll-tick,daily-report}`                             | Poll Lenco + emit daily reconciliation report (+ retry + error-page)                                                                                                                                                                                                                                                                                                                                                                                                | M08-P07 / VD-P06       |
| `reservation-sweeper.json`        | Every 2m                                                     | `POST /internal/stock-sweeper/tick`                                                  | Expire stale stock reservations                                                                                                                                                                                                                                                                                                                                                                                                                                     | M07-P02                |
| `funnel-abandon.json`             | Every 5m                                                     | `POST /internal/funnel/abandon-tick`                                                 | Sweep abandoned checkout funnels for analytics                                                                                                                                                                                                                                                                                                                                                                                                                      | M07-P08                |
| `waha-intake-sweeps.json`         | Every 1h                                                     | `POST /internal/intake/{expire-sessions,purge-messages,purge-links}`                 | D35 intake ops: expire stale sessions via the guarded transition · null `raw_excerpt` past `purge_after` (§12 retention, IDs/dispositions kept) · delete expired **unredeemed** review links                                                                                                                                                                                                                                                                        | M18-P07                |
| `waha-intake-digest.json`         | Daily 07:00 UTC                                              | `GET /internal/intake/metrics`                                                       | Reviewer-queue digest: sessions awaiting admin review, completion mix, listings created, drop dispositions → founder WhatsApp (Lane 1)                                                                                                                                                                                                                                                                                                                              | M18-P07                |
| `waha-otp-handoff.json`           | Authenticated webhook (inactive; WAHA send disabled)         | Private WAHA `POST /api/sendText`                                                    | Source-only staging Supabase Auth OTP transport draft; see the [OTP draft gates](#otp-draft-gates). No runtime acceptance or delivery claim.                                                                                                                                                                                                                                                                                                                        | Staging OTP draft      |
| `birthday-greetings.json`         | Daily 08:00 Africa/Lusaka                                    | `POST /internal/birthdays/tick` → `POST /internal/gifts/redact-tick`                 | Growth (flags `birthday_greetings` + `coupons`, default off): one consented birthday greeting (in-app + WhatsApp outbox, marketing class) and a single-use personal coupon per adult per calendar year — idempotent via `birthday_greetings` unique key; 29 Feb greeted on 28 Feb in non-leap years. Then redacts gift recipients' phone/message 30 days after the gift's orders finish (DPA)                                                                       | growth-coupons         |
| `analytics-retention.json`        | Daily 03:00 UTC                                              | `POST /internal/analytics/{retention-tick,v2-retention-tick}`                        | DPA retention sweep: NULL person-links >30d (search_query_log / funnel_events / analytics_events), then the flag-gated analytics_v2 sweep (1A-07)                                                                                                                                                                                                                                                                                                                   | M16-P07                |
| `analytics-rollup.json`           | Daily 02:15 UTC                                              | `POST /internal/analytics/rollup-tick`                                               | Flag-gated (`analytics_v2_rollups`) daily rollups: missing days of the last 7 plus yesterday → `analytics_daily_rollup` / `analytics_search_daily` (aggregates only)                                                                                                                                                                                                                                                                                                | Intel 1B-01            |
| `export-purge.json`               | Daily 04:00 UTC                                              | `POST /internal/privacy/export-purge-tick`                                           | DPA sweep: delete data-export bundles older than `DATA_EXPORT_TTL_HOURS` (24h) from `private-artifacts/data-exports/`                                                                                                                                                                                                                                                                                                                                               | FIX-L                  |
| `embeddings-cron.json`            | Every 5m                                                     | `POST /internal/embeddings/tick`                                                     | Generate embeddings for pending catalog rows                                                                                                                                                                                                                                                                                                                                                                                                                        | M06-P01                |
| `event-release.json`              | Every 1h                                                     | `POST /internal/event-release/tick`                                                  | Release due event-escrow phases                                                                                                                                                                                                                                                                                                                                                                                                                                     | M10-P08                |
| `event-refund-jobs.json`          | Every 5m                                                     | `POST /internal/event-refund-jobs/tick`                                              | Sweep organiser-cancellation refund jobs (`event_refund_jobs`) — executes `execute_refund` off the cancel HTTP path; fails the tick when `dead` or `manual_review` counters are non-zero (link `money-workflow-error-alert.json` before Wave B activation)                                                                                                                                                                                                          | Prompt G / VD-P06      |
| `event-advance-debts.json`        | Every 6h                                                     | `POST /internal/event-advance-debts/tick`                                            | Enforce overdue organiser advance debts: blacklist + legal follow-up flag, suspend via the guarded `transition_vendor_suspend` (audited); fails the tick when `debts_flagged` > 0 so the error handler alerts ops. Inactive; needs `INTERNAL_EVENT_ADVANCE_DEBTS_TOKEN`                                                                                                                                                                                             | Event ticket integrity |
| `tickets-issue.json`              | Every 60s                                                    | `POST /internal/tickets/issue-tick`                                                  | Issue tickets for paid ticket orders                                                                                                                                                                                                                                                                                                                                                                                                                                | M10                    |
| `tickets-release.json`            | Every 2m                                                     | `POST /internal/tickets/release-tick`                                                | Release stale ticket holds                                                                                                                                                                                                                                                                                                                                                                                                                                          | M10                    |
| `uptime-alert.json`               | Webhook (UptimeRobot)                                        | WhatsApp Cloud API (direct)                                                          | Page founder on downtime; requires `X-Uptime-Secret` / `$env.UPTIME_WEBHOOK_SECRET`                                                                                                                                                                                                                                                                                                                                                                                 | M16-P06 / VD-P05       |
| `backup.json`                     | Daily 02:00 Africa/Lusaka (+ 04:00 watchdog; manual webhook) | SSH → `infra/scripts/db-dump.sh` (OCI Object Storage)                                | Independent nightly logical DB dump + missed-schedule watchdog + **deduplicated** failure alerts; manual `backup-manual` **dump** webhook (there is no restore webhook — restores are run by hand per the DR runbook). Review card: `docs/ops/n8n-backup-and-alerts.md`                                                                                                                                                                                             | VD-P04                 |
| `ops-alert-router.json`           | Error workflow + ops-ack webhooks (not scheduled)            | n8n executions API read (`GET /api/v1/executions`) for recovery checks; Resend email | Source copy of the production Ops alert router (ships inactive; live copy is managed in n8n). Money jobs alert on the first failure; allowlisted single-trigger money jobs whose next run succeeds within one run interval + 1 min auto-resolve with a RECOVERED note, everything else escalates at 10 min. Needs a read-only n8n API credential, `N8N_PUBLIC_API_URL` and `recovered` / `recovered_at` columns on `ops_alert_incidents`. See `infra/n8n/README.md` | ops-alert-recovery     |

> **Backup status:** repo artifact is **CODE_COMPLETE** (`active: false`). **G7 PASS** still
> requires a real dated OCI dump + timed restore evidence — see `docs/ops/backup-runbook.md`
> and `docs/ops/backup-restore-drill.md`. Supabase dashboard backups alone are insufficient.
> Consolidated review + **unchecked founder activation checklist** for backup **and** the shared
> failure alert: `docs/ops/n8n-backup-and-alerts.md`.

### OTP draft gates

`infra/n8n/build-waha-otp-handoff.mjs` generates `waha-otp-handoff.json` locally.
The draft is unpublished and inactive; its HMAC and WAHA send nodes are disabled. It consumes
the Edge transport's signed version-1 envelope and returns only
`{ accepted: true, requestId }` after a matching provider acceptance. `PENDING`
alone is insufficient; acceptance is not handset delivery. There is no automatic
retry or SMS fallback, including after an uncertain send outcome.

Do not import, activate, or send from this draft. The repository-pinned n8n 1.82.1
Crypto node is version 1 and requires a secret parameter; it does not declare a
`crypto` credential. This template leaves that parameter empty and the HMAC node
disabled: validated input has no calculated HMAC, so signature verification fails
before reservation or provider work. An owner must separately review a supported secret binding without
plaintext secrets in workflow exports. The actual target n8n version and all node
and response behavior still require verification. The dedicated webhook, replay
database, and WAHA credential IDs are placeholders, not provisioned credentials.
See the [pinned Crypto node source](https://github.com/n8n-io/n8n/blob/n8n%401.82.1/packages/nodes-base/nodes/Crypto/Crypto.node.ts).

Durable replay requires the separately owned private `otp_replay` schema, restricted
login and pinned search path, expiry maintenance, and native concurrency/outage
proof. Those dependencies are not applied by this unit. The draft stores only a
request ID and expiry in its reservation query; it does not store OTP or phone
content there. Completed, error, manual, and progress execution saving are disabled,
but these settings do not prove zero in-flight persistence, backup retention, or
operator access. Retention/deletion, backups, access, credential bindings, deployed
Edge/Auth hook identity, and bounded staging acceptance remain owner gates. Keep
`SMS_OTP_TRANSPORT=disabled` and `WAHA_OTP_ENABLED=false`; source selection defaults
and placeholder references are not evidence of actual hosted configuration.

### Founder digest aggregates (`admin-digest.json`)

`POST /internal/digest` (internal-token guarded, read-only) returns:

| Field             | Source (read-only)                                            |
| ----------------- | ------------------------------------------------------------- |
| `gmv_ngwee`       | `orders` × `order_items` (non-cancelled) — dashboard truth    |
| `orders`          | `orders` grouped by status (total + by-status)                |
| `payouts_due`     | `payouts` where `status = 'pending'` (count + `amount_ngwee`) |
| `reconciliation`  | latest `reconciliation_reports` row (green/red)               |
| `kyc_queue_depth` | `kyc_records` where `status = 'pending'`                      |
| `flags_pending`   | `flags` where `status = 'open'`                               |

Numbers reuse the admin-dashboard aggregation helpers so the digest matches the
dashboard exactly.

## Import (staging)

1. Open n8n at `https://n8n.vergeo5.com` (behind Caddy + basic auth).
2. **Workflows → Import from file** — select JSON from `infra/n8n/`.
3. Create **HTTP Header Auth** credentials (`Vergeo5 Internal N8N`,
   `Vergeo5 Internal Digest`, `Vergeo5 WhatsApp Cloud API`) with the matching
   `X-Internal-Token` / `Authorization` header, or bind to the `$env` token.
4. Replace `REPLACE_WITH_CREDENTIAL_ID` in each imported workflow.
5. Ensure n8n `$env` has `API_URL` and the tokens listed under [Security](#security).
6. Activate workflows only after F5 (WhatsApp) and the dispatch tick are live.

## Export (keeping the registry in sync)

1. In n8n, **Workflows → ⋯ → Download** the workflow JSON.
2. Overwrite the matching `infra/n8n/*.json`; scrub credential IDs back to
   `REPLACE_WITH_CREDENTIAL_ID` and confirm no secrets are inlined (tokens stay `$env`).
3. Add/keep the workflow's row in the [Registry](#registry) table — the completeness
   test (`test_n8n_registry.py`) fails if a JSON file is missing from this doc.

## Dispatch chain

```mermaid
flowchart LR
  n8n_tick[M14 operational tick] --> api_enqueue[POST internal tick]
  api_enqueue --> outbox[(notification_outbox)]
  dispatch[notification-dispatch.json] --> api_dispatch[POST /internal/dispatch/tick]
  api_dispatch --> outbox
  dispatch --> api_web_push[POST /internal/dispatch/web-push-tick]
  outbox --> wa[WhatsApp adapter]
  wa --> sms[SMS fallback]
  sms --> email[Email tertiary]
  digest[admin-digest.json] --> api_digest[POST /internal/digest]
  api_digest --> wa_direct[WhatsApp Cloud API - founder]
```

## Live prod workflow not in `infra/n8n/`: "payment reconciliation crons"

Prod runs n8n workflow `C1MpTNjrfLACMG3f` ("Vergeo5 — payment reconciliation crons"), which
was created in n8n directly. It is not the inactive `reconciliation.json` template. It runs
the webhook drain (1m), reconciliation poll (30m), payment sweeper (10m) and daily report
(02:00 Lusaka = 00:00 UTC). Failures go to the "Ops alert router (production)" workflow
(`ma444zE8RFJCtcvl`), which emails the operators through Resend.

Changed 2026-12-05 (before: version `ff90171d-3a29-4bec-918d-99f2ccd7941f`, after:
`7affb4f3-93d1-406a-b3ca-c332abd8b2bb`):

1. "Webhook drain tick" retries 3 times, 5 s apart, so a short API restart during a deploy
   no longer pages.
2. New Code node "Fail If Needs Attention" after "Daily reconciliation report": when the
   response has `needs_attention: true` it throws with only the `attention_reasons` keys, so
   real mismatches reach the email router. Policy-only caveats never set the flag. Older API
   builds without the field pass through unchanged.

Restore the earlier version with n8n version history if needed.
