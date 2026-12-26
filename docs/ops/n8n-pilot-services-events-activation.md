# Pilot services & events n8n ticks — activation checklist (Batch Q8)

**Status: repo-only.** The four workflow JSON files ship **`active: false`**. Regenerate them with
`node scripts/n8n/build-pilot-services-events-ticks.mjs` after editing the builder.

**Do not import, publish, or activate** any of these workflows from an agent session. King (or an
operator with explicit approval) performs import and activation on the target n8n instance only,
using `docs/ops/n8n-activation-runbook.md` and `docs/ops/n8n-backup-and-alerts.md` for the shared
money failure alert.

## Keep `service-auto-confirm.json` off in the pilot

Founder decision, 25 Dec 2026: a service payment is **never** released automatically because the
customer stays quiet. Reminders go out at 24 and 48 hours, and the founder decides at 72 hours.

- `service-auto-confirm.json` stays **inactive** on production and staging. Do not import it with the
  other three, and do not activate it without a new founder decision.
- It has its own switch, `N8N_SERVICE_AUTO_CONFIRM_DRY_RUN`, so turning on the other ticks with
  `N8N_PILOT_TICKS_DRY_RUN=false` never arms it.
- A job the customer already acknowledged and pays in full later is not closed by itself: the
  customer confirms again, or staff handle it by hand.

## Why these ticks exist

Customer entry points for **services** and **events** stay behind `services_live` and `events_live`
until background settlement jobs run in production (`app/services/pilot_gate.py`). These ticks
are the n8n schedules that call the API internal-token endpoints:

| Workflow file               | Endpoint                                     | Purpose                                                                                                            |
| --------------------------- | -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `event-release.json`        | `POST /internal/event-release/tick`          | Release due event-escrow phases                                                                                    |
| `event-refund-jobs.json`    | `POST /internal/event-refund-jobs/tick`      | Execute organiser-cancellation refund jobs                                                                         |
| `rfq-job-expiry.json`       | `POST /internal/jobs/expire-tick`            | Close stale open RFQ jobs and notify customers                                                                     |
| `service-auto-confirm.json` | `POST /internal/job-completion/auto-confirm` | Complete funded, buyer-acknowledged service jobs past the provider-complete window. **Keep inactive in the pilot** |

Each export includes: **HTTP 200 + JSON body assertion**, **3× transport retry / 5 s backoff**
(not on `event-refund-jobs.json`: one attempt, the next run is the retry), **workflow execution timeout**, **`settings.errorWorkflow`** placeholder
(`REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID` → bind to `money-workflow-error-alert.json` on import),
and **`N8N_PILOT_TICKS_DRY_RUN`** (only the exact value `false` calls the API; unset or anything else
skips the POST and emits zero counters; `service-auto-confirm.json` reads `N8N_SERVICE_AUTO_CONFIRM_DRY_RUN` instead). n8n reads it from its env file, so changing it needs
`docker compose up -d --force-recreate n8n` (`n8n-staging` on staging); a plain restart keeps the old value.

## Preconditions (all environments)

- [ ] API env vars set and rotated (never the `dev-internal-*` defaults): `INTERNAL_EVENT_RELEASE_TOKEN`, `INTERNAL_EVENT_REFUND_JOBS_TOKEN`, `INTERNAL_JOB_JOBS_TOKEN`, `INTERNAL_JOB_COMPLETION_TOKEN`, plus `API_URL` in n8n.
- [ ] n8n `$env.N8N_PILOT_TICKS_DRY_RUN` is **`true`** until the wiring test below passes; flip to **`false`** only immediately before the first live tick (or leave `true` for read-only schedule validation).
- [ ] Shared handler `infra/n8n/money-workflow-error-alert.json` is **imported**, credentials verified, and **activated** on the target instance **before** linking it from the ticks (`docs/ops/n8n-backup-and-alerts.md` §3).

## Per-workflow import (inactive)

For each file in the table above except `service-auto-confirm.json`:

- [ ] Import at the approved git SHA; bind the Header Auth credential (names in `docs/ops/n8n-workflows.md` registry).
- [ ] Set **Settings → Error workflow** to the instance-local ID of **Vergeo5 — Shared Workflow Failure Alert** (replace `REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID` in the export).
- [ ] Confirm the workflow remains **Inactive** after import.
- [ ] Record workflow ID, version, credential names (not secrets), and operator/date in the restricted ops log.

## Wiring test (dry-run, still inactive)

Run this **only on the separate staging n8n**. `API_URL` is shared by every workflow on an instance,
so never change it on production.

With `N8N_PILOT_TICKS_DRY_RUN=true`:

- [ ] Manually execute each workflow once; expect **success** with `dry_run: true` and zero counters in the execution output.
- [ ] Set `N8N_PILOT_TICKS_DRY_RUN=false`, recreate n8n, and execute **one** manual run per workflow.
- [ ] Capture HTTP **200**, `dry_run: false` and a JSON body matching the API response models (counters only in n8n output, no PII).
- [ ] Force a failure: activate one tick with a wrong token and let a **scheduled** run fail (manual runs do not call the error workflow). Confirm **one** deduplicated founder page, then restore the token.

## Activation gates (founder)

Activate **only after** staging proofs and **only in the order** that matches your rollout plan:

- [ ] `N8N_PILOT_TICKS_DRY_RUN=false` on the instance (recreate n8n); evidence must show `dry_run: false`.
- [ ] Before `events_live`: `PAYOUTS_ENABLED` is on (while it is off, refund jobs report `skipped` and nothing is refunded) and the `/internal/payouts/retry` job is scheduled (this tick only queues the payout).
- [ ] Before `services_live`: a manual process exists for finished jobs the customer has not confirmed (reminders at 24 and 48 hours, founder decides at 72 hours). Nothing closes them by itself.
- [ ] Staging: the three ticks (not `service-auto-confirm.json`) active on schedule for ≥24 h with no unexplained `dead` / `manual_review` failures on `event-refund-jobs.json`.
- [ ] Production: `events_live` / `services_live` flip plan approved and paired with these schedules (do not flip customer flags before ticks are proven on staging).
- [ ] Activate `event-release.json` and `event-refund-jobs.json` (events money path).
- [ ] Activate `rfq-job-expiry.json` (services). Leave `service-auto-confirm.json` inactive.
- [ ] Post-activation: verify first scheduled execution per workflow in n8n execution list; attach timestamps to the launch evidence pack.

## Rollback

- [ ] Set workflow **Inactive** on the failing tick first (stops new money side-effects).
- [ ] Then set `N8N_PILOT_TICKS_DRY_RUN=true` and recreate n8n to freeze API writes while diagnosing.
- [ ] If customer flags were flipped, set `events_live` / `services_live` **off** in admin feature flags (`docs/ops/pilot-prod-flags.md`).
- [ ] Re-import last-good JSON from git at a known SHA if the definition regressed.

## References

- Registry rows: `docs/ops/n8n-workflows.md`
- Builder + tests: `scripts/n8n/build-pilot-services-events-ticks.mjs`, `scripts/n8n/build-pilot-services-events-ticks.test.mjs`, `services/api/tests/test_pilot_services_events_n8n_batch_q8.py`
