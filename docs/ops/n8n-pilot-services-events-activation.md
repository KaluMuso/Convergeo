# Pilot services & events n8n ticks — activation checklist (Batch Q8)

**Status: repo-only.** The four workflow JSON files ship **`active: false`**. Regenerate them with
`node scripts/n8n/build-pilot-services-events-ticks.mjs` after editing the builder.

**Do not import, publish, or activate** any of these workflows from an agent session. King (or an
operator with explicit approval) performs import and activation on the target n8n instance only,
using `docs/ops/n8n-activation-runbook.md` and `docs/ops/n8n-backup-and-alerts.md` for the shared
money failure alert.

## Why these ticks exist

Customer entry points for **services** and **events** stay behind `services_live` and `events_live`
until background settlement jobs run in production (`app/services/pilot_gate.py`). These four ticks
are the n8n schedules that call the API internal-token endpoints:

| Workflow file | Endpoint | Purpose |
| --- | --- | --- |
| `event-release.json` | `POST /internal/event-release/tick` | Release due event-escrow phases |
| `event-refund-jobs.json` | `POST /internal/event-refund-jobs/tick` | Execute organiser-cancellation refund jobs |
| `rfq-job-expiry.json` | `POST /internal/jobs/expire-tick` | Close stale open RFQ jobs and notify customers |
| `service-auto-confirm.json` | `POST /internal/job-completion/auto-confirm` | Auto-confirm service jobs past the provider-complete window |

Each export includes: **HTTP 200 + JSON body assertion**, **3× transport retry / 5 s backoff**,
**workflow execution timeout**, **`settings.errorWorkflow`** placeholder
(`REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID` → bind to `money-workflow-error-alert.json` on import),
and **`N8N_PILOT_TICKS_DRY_RUN`** (when `true`, the schedule skips the POST and emits zero counters).

## Preconditions (all environments)

- [ ] API env vars set and rotated (never the `dev-internal-*` defaults): `INTERNAL_EVENT_RELEASE_TOKEN`, `INTERNAL_EVENT_REFUND_JOBS_TOKEN`, `INTERNAL_JOB_JOBS_TOKEN`, `INTERNAL_JOB_COMPLETION_TOKEN`, plus `API_URL` in n8n.
- [ ] n8n `$env.N8N_PILOT_TICKS_DRY_RUN` is **`true`** until the wiring test below passes; flip to **`false`** only immediately before the first live tick (or leave `true` for read-only schedule validation).
- [ ] Shared handler `infra/n8n/money-workflow-error-alert.json` is **imported**, credentials verified, and **activated** on the target instance **before** linking it from the four ticks (`docs/ops/n8n-backup-and-alerts.md` §3).

## Per-workflow import (inactive)

For each file in the table above:

- [ ] Import at the approved git SHA; bind the Header Auth credential (names in `docs/ops/n8n-workflows.md` registry).
- [ ] Set **Settings → Error workflow** to the instance-local ID of **Vergeo5 — Shared Workflow Failure Alert** (replace `REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID` in the export).
- [ ] Confirm the workflow remains **Inactive** after import.
- [ ] Record workflow ID, version, credential names (not secrets), and operator/date in the restricted ops log.

## Wiring test (dry-run, still inactive)

With `N8N_PILOT_TICKS_DRY_RUN=true` on the instance:

- [ ] Manually execute each workflow once; expect **success** with `dry_run: true` and zero counters in the execution output.
- [ ] Set `N8N_PILOT_TICKS_DRY_RUN=false` and point `API_URL` at **staging**; execute **one** manual run per workflow against staging.
- [ ] Capture HTTP **200** and a JSON body matching the API response models (counters only in n8n output — no PII).
- [ ] Force a failure (wrong token) and confirm **one** deduplicated founder page from the money error handler, not from duplicate inline nodes.

Return `N8N_PILOT_TICKS_DRY_RUN` to `true` until the launch window.

## Activation gates (founder)

Activate **only after** staging proofs and **only in the order** that matches your rollout plan:

- [ ] Staging: all four ticks active on schedule for ≥24 h with no unexplained `dead` / `manual_review` failures on `event-refund-jobs.json`.
- [ ] Production: `events_live` / `services_live` flip plan approved and paired with these schedules (do not flip customer flags before ticks are proven on staging).
- [ ] Activate `event-release.json` and `event-refund-jobs.json` (events money path).
- [ ] Activate `rfq-job-expiry.json` and `service-auto-confirm.json` (services money path).
- [ ] Post-activation: verify first scheduled execution per workflow in n8n execution list; attach timestamps to the launch evidence pack.

## Rollback

- [ ] Set workflow **Inactive** on the failing tick first (stops new money side-effects).
- [ ] Set `N8N_PILOT_TICKS_DRY_RUN=true` to freeze API writes while diagnosing.
- [ ] If customer flags were flipped, set `events_live` / `services_live` **off** in admin feature flags (`docs/ops/pilot-prod-flags.md`).
- [ ] Re-import last-good JSON from git at a known SHA if the definition regressed.

## References

- Registry rows: `docs/ops/n8n-workflows.md`
- Builder + tests: `scripts/n8n/build-pilot-services-events-ticks.mjs`, `scripts/n8n/build-pilot-services-events-ticks.test.mjs`, `services/api/tests/test_pilot_services_events_n8n_batch_q8.py`