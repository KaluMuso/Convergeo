# Ops alerts: uptime, money, capacity (pilot)

Five new n8n workflows plus one read-only API endpoint and one host script. **Everything ships
inactive; King switches workflows on, one at a time.** None of them changes the live "Ops alert
router (production)" (`ma444zE8RFJCtcvl`), so no router backup is needed for this change. They send
email with the same format as the router: from `Convergeo Alerts <alerts@mail.vergeo5.com>`,
subject `[Convergeo Alert P0] <category> - <key>` (the router still says Vergeo5, so update any Gmail filter), to the addresses in n8n env `OPS_ALERT_EMAIL_TO` (comma separated; the send fails loudly if it is unset). Workflow timezone is Africa/Lusaka.

> **SMS: not live.** The only SMS code is the Africa's Talking adapter, which needs `AT_API_KEY`,
> `AT_USERNAME`, `AT_SENDER_ID` (blocked on the PACRA renewal). P0 workflows therefore carry an SMS
> node that is **disabled**. Until it is enabled, P0 means email only. To enable later: set `AT_*`
> and `OPS_ALERT_SMS_TO` in n8n env, then enable the node "SMS P0 (disabled until provider live)".

## What each alert does

| Alert                                                                    | Sev | Workflow                | Rule                                                                        |
| ------------------------------------------------------------------------ | --- | ----------------------- | --------------------------------------------------------------------------- |
| Shop, vendor, admin, API or API not ready down                           | P0  | `ops-uptime-checks`     | 3 failed 1-minute checks in a row; one email per outage; one recovery email |
| API p95 over 1.5 s                                                       | P1  | `ops-metrics-ingest`    | 2 consecutive 5-minute windows (10 min), at least 10 requests               |
| 5xx over 2%                                                              | P1  | `ops-metrics-ingest`    | one 5-minute window, at least 20 requests                                   |
| Supabase CPU over 70% / connections over 80%                             | P1  | `ops-metrics-ingest`    | 3 windows (15 min). Needs the Supabase scrape (see below)                   |
| Hetzner CPU or memory over 80%                                           | P1  | `ops-metrics-ingest`    | 3 windows (15 min)                                                          |
| Hetzner disk over 80%                                                    | P1  | `ops-metrics-ingest`    | immediately                                                                 |
| Metrics pushes stopped                                                   | P1  | `ops-metrics-ingest`    | no push for 20 minutes (only after the first push is seen)                  |
| Lenco webhook failures                                                   | P0  | `ops-money-checks`      | any webhook unprocessed after 10 min, or 3+ bad signatures in 15 min        |
| Payment stuck                                                            | P0  | `ops-money-checks`      | initiated/pending for over 30 min (created in the last 24 h)                |
| Lenco balance below payouts due                                          | P0  | `ops-money-checks`      | 2 checks (10 min). Read-only `GET /accounts`; moves no money                |
| Lenco balance unreadable                                                 | P1  | `ops-money-checks`      | 30 minutes (otherwise the low-balance alert would be silently blind)        |
| Video clips stuck in screening                                           | P1  | `ops-money-checks`      | in `screening` for over 30 min; again daily or if more                      |
| Cloudinary 70%, Supabase 80%, spend over $50, in-stock listings -10%/day | P2  | `ops-p2-digest`         | daily 08:00, email only when something crossed or could not be read         |
| Weekly production Lighthouse under 90                                    | P2  | `ops-lighthouse-weekly` | Mondays 08:30, 3 pages, mobile                                              |

Payouts due = released balance that is ready to pay plus pending and processing payouts.
Spend is an estimate: `OPS_FIXED_MONTHLY_USD` (hosting etc., set by King) plus OpenRouter month to date.
The in-stock listings number (`in_stock_listings`) is also in the `ops-money` response for the 18:00 supply report.

## Known limits (be honest about these)

- n8n runs on the same Hetzner box as the API. If the whole box dies, no n8n alert can fire.
  So `ops-uptime-checks` cannot report the box itself being down (no n8n means no alert, and the same box
  also serves the API). Backstop option, not created: a free outside monitor (UptimeRobot free, 5-minute
  interval, or Better Stack free) watching `https://api.vergeo5.com/readyz` and `https://www.vergeo5.com/en/health`
  with an email to King; monitor table in `infra/uptimerobot.md`. King creates that account, nothing is created for him.
- Expected answers the check treats as UP: admin answers 302 to `*.cloudflareaccess.com` (redirect is not followed);
  vendor may answer with the Vercel browser check (`x-vercel-mitigated: challenge` or "Vercel Security Checkpoint").
  A plain 403, 404, 5xx or timeout on either is DOWN. Only a redirect to `https://<name>.cloudflareaccess.com/` counts for admin.
  "Up" for admin and for the vendor browser check only proves that Cloudflare Access / Vercel answer, not that the app behind them works.
- If Resend refuses the alert email, the workflow retries it on the next minute (normally one email per outage; if Resend accepts the mail but the reply is lost, the next minute can send one duplicate). The email node itself does not retry (a node retry would resend the other alerts in the same run); the next minute does. If Resend refuses mail for a whole outage, nothing is sent at all, so check the `Confirm email sent` output after the alert test (no items means the email was accepted; an item saying "email not accepted" means it failed) (step 6; a healthy dry run sends nothing, so that node does not run). An API outage can send two emails (`/healthz` and `/readyz`): one per check.
- n8n static data (counters, open incidents) survives restarts but not a workflow re-import: re-importing
  resets "open" state, so a still-failing check will alert again.
- Supabase CPU/connections depend on the Supabase Metrics API (beta) and the metric names
  `node_cpu_seconds_total`, `pg_stat_database_numbackends`, `pg_settings_max_connections`. The parser is
  unit-tested against sample text only; confirm one real scrape before relying on it. Missing values never alert.
- Cloudinary `usage` field names and the Supabase read-only SQL call are written from docs; the dry run
  below confirms them against the live responses. Anything unreadable is reported in the digest, not hidden.

## Stuck clips

A clip is in `screening` from the moment the shop starts the upload. It leaves when Cloudinary tells the API the clip
is ready. It gets stuck in two ways, and the alert can't tell them apart:

- **Never uploaded:** the shop closed the page or lost its connection. Nothing was processed, so nothing was spent.
- **The callback failed:** Cloudinary tries again for about 20 minutes, then stops. A callback that reached the API is
  stored, and `clip-callbacks-sweep` (n8n, every 15 minutes) finishes it and counts the cost once.

A stuck clip is not published and is not in the admin queue.

1. Check in n8n that `clip-callbacks-sweep` is switched on, and open its last run: a green run can still show `failed`
   above 0. If it is off or `failed` is not 0, fix that first. Then wait until the clip is at least an hour old and the
   job has run twice since. It takes a callback only 30 minutes after it arrived, so the alert often comes before the
   job had its first turn. It finishes every stored callback by itself.
2. Find the clips that are left (Supabase SQL editor, read-only):
   `select id, vendor_id, created_at, updated_at from public.video_clips where status = 'screening' and updated_at < now() - interval '30 minutes' order by updated_at;`
   Then list the callbacks that are stored but not finished:
   `select event_id, created_at, raw->>'public_id' as video from public.webhook_events where provider = 'cloudinary' and processed_at is null and raw is not null order by created_at;`
   Don't reject a clip that is in this list. The job still has to finish it, and a rejected clip can't be brought back.
3. Look in the Cloudinary media library for the video `clips/<vendor_id>/<clip_id>` (staging has its folder prefix in
   front).
   - **No video:** wait until the clip is an hour old, because an upload on a slow connection may still be running.
   - **Video is there:** look in the API log for `clip spend accounting failed` or a 5xx on `/webhooks/cloudinary`. A
     403 there means the webhook secret is wrong or missing. If
     there is no callback at all, check the notification URL (`clips-pilot-enablement.md`, step 5 of the Cloudinary
     checks). Fix the cause first.
4. Reject the clip on the admin page `/en/clips/<clip_id>`, with a reason that fits ("The video didn't finish
   uploading. Please upload it again."). The shop gets that reason. Stuck and rejected clips still count towards the
   shop's weekly limit, so it may have to wait before it uploads again.
5. If the video is in Cloudinary but no callback was stored (it isn't in the second list of step 2), note the clip for
   the monthly check: its cost is missing.

The alert clears at the next check after the last stuck clip is handled.

## API change (read-only)

`GET /internal/n8n/reports/ops-money` (internal token). Returns counts and totals only: webhook
bad-signature and unprocessed counts, stuck payments, Lenco available balance, payouts due, in-stock
listings, video clips stuck in screening. No references, phones or emails. The Lenco balance uses
`GET /accounts` only. It needs a prod API release; until then `ops-money-checks` and `ops-p2-digest` get a 404 and stay quiet (no false alarms).

## Import steps (King or the Merge and deploy thread; staging not required, nothing is active)

1. Back up n8n: `/usr/local/bin/vergeo5-n8n-backup` (standard habit; the live router is not touched).
2. n8n: Import from file each `infra/n8n/ops-*.json` listed above. Leave **inactive**.
3. Credentials (replace each `REPLACE_WITH_CREDENTIAL_ID`):
   - `Resend (ops alerts)`: the same Header Auth credential the router's email node uses (`Authorization: Bearer ...`).
   - `Ops Metrics Push Auth`: new Header Auth, header name `X-Ops-Metrics-Secret`, value `openssl rand -hex 32`.
   - `Vergeo5 Internal N8N`: existing credential used by the other report workflows.
   - `Cloudinary usage (read-only)`: Basic Auth, API key and secret (usage reads only).
   - `Supabase Management (read-only)`: Header Auth `Authorization: Bearer <account access token>`. **Risk:** this is a Supabase account-wide Management API token. The database/query endpoint it calls can run ANY SQL on every project in the account, and the token cannot be scoped read-only. The workflow only sends one fixed size query, but a leaked n8n credential means full database access. Either accept that risk knowingly (King's call), or skip this credential: the digest then reports "Could not read: Supabase size" and you check the Supabase dashboard weekly instead. A scoped alternative needs a read-only database role plus a migration, which is not in this PR.
   - `OpenRouter (usage read)`: Header Auth `Authorization: Bearer <key>`.
4. n8n env: `OPS_ALERT_EMAIL_TO`, `API_URL`, `INTERNAL_N8N_TOKEN` (already set for the other reports), `CLOUDINARY_CLOUD_NAME`,
   `OPS_SUPABASE_PROJECT_REF` (`dpadrlxukcjbewpqympu`), `OPS_SUPABASE_DB_LIMIT_BYTES`,
   `OPS_SUPABASE_STORAGE_LIMIT_BYTES`, `OPS_FIXED_MONTHLY_USD`.
5. Host push (only for `ops-metrics-ingest`): copy `infra/scripts/ops_metrics_push.py` to
   `/usr/local/bin/vergeo5-ops-metrics-push` (0755); create `/root/vergeo5-ops-metrics.env` (`chown root:root`, `chmod 600`; the cron line refuses to run otherwise) with
   `OPS_METRICS_SECRET` (same value as the credential) and optionally `OPS_SUPABASE_URL` +
   `OPS_SUPABASE_SECRET_KEY`; install `infra/cron/vergeo5-ops-metrics.cron` as `/etc/cron.d/vergeo5-ops-metrics`.

## Dry run per workflow (before activating)

Code logic is covered by `node --test infra/n8n/ops-alerts.test.mjs` (thresholds, sustained windows,
dedupe, recovery, missing data) and `services/api/tests/test_ops_money_report.py`. On the server:

- **uptime**: Execute once manually (after setting the alert address); expect no email. Temporarily point "Check Shop" at a dead URL, run three times,
  expect exactly one P0 email (not a second one on run four); restore the URL and run once, expect one RECOVERED email. (Manual runs do not keep
  static data between executions, so do this step with the workflow active for four minutes, then deactivate.)
- **metrics**: `curl -X POST https://n8n.vergeo5.com/webhook-test/ops-host-metrics -H 'X-Ops-Metrics-Secret: ...' -d '{"host":{"disk_pct":95}}'`
  with the workflow open in the editor; expect one P1 disk email. Wrong secret gives 403 and no email.
- **money**: after the prod API release, "Execute workflow": `Fetch Ops Money` must return the 8 fields with a real
  `lenco_available_balance_ngwee`. Expect no email. A null balance for 30 minutes is the P1 "unreadable" alert.
- **P2 digest / Lighthouse**: Execute once; check every HTTP node returns data. The digest emails only if something
  crossed or could not be read, so "Could not read: ..." in the first run points at a credential or env var to fix.

## Activation order for King

1. `ops-uptime-checks` (no API release needed). 2. `ops-lighthouse-weekly`. 3. `ops-metrics-ingest`, then install the host cron.
2. After the next prod API release: `ops-money-checks`, then `ops-p2-digest`.

## Rollback

Deactivate the workflow. Remove `/etc/cron.d/vergeo5-ops-metrics` to stop the host push. The API endpoint is read-only and can stay.

## Workflow failure alert (error workflow, issue 1363)

`infra/n8n/ops-failure-alert.json` emails King when a linked ops workflow (for example the Ops alert router) fails, without relying on the router itself. It ships inactive, reads no n8n environment variables, and sends metadata only (workflow name, last node, status), once per 30 minutes per workflow and node.

1. Import the file. Open node "Settings (alert address)", replace `REPLACE_WITH_ALERT_EMAIL` with the address, and set the label (`production`, or `staging` in a staging copy). Until you do, it fails loudly.
2. Open node "Email Both Operators" and pick the `Resend (ops alerts)` credential.
3. **Publish / activate this workflow.** n8n does not run an unpublished error workflow: no execution, no email, no warning. Publish it again after any later edit (n8n runs the published version, not the draft). The repo file stays `active: false`.
4. In each workflow to watch (router `ma444zE8RFJCtcvl`, and the staging drafts in a staging copy), Settings, "Error workflow", choose this workflow. This edits a live workflow, so it is King's or the Merge and deploy thread's step, not part of this PR.
5. Test: the failure must come from an automatic run (schedule or webhook) of a published watched workflow; n8n does not run error workflows for manual executions. Expect one email. No items out of "Confirm email sent" means Resend accepted it.
6. Limits: it only fires when an execution of a linked workflow errors. A workflow that is switched off, or n8n itself down, needs the uptime check and an outside monitor. The router's own email node continues on error, so if Resend refuses the router's email the router run still looks successful and this workflow does not fire. Both use the same Resend credential, so a Resend outage or revoked key silences both.

## Turn on website down alerts (King, about 10 minutes)

1. Back up n8n (`/usr/local/bin/vergeo5-n8n-backup`).
2. n8n: Workflows, Import from file, `infra/n8n/ops-uptime-checks.json`. It imports inactive.
3. Open node "Email Both Operators", pick the credential `Resend (ops alerts)` (the same Header Auth the router email uses).
4. Open the node "Settings (alert address)" and replace `REPLACE_WITH_ALERT_EMAIL` with the alert address (comma separated for more than one), then save. Until you do, every run fails loudly with a message naming this node. This workflow reads no n8n environment variables, so no n8n setting or restart is needed. The alert router's one `$env` read (node "Find Later Runs") continues on error, so it proves nothing about env access either.
5. Dry run: in the editor click "Execute workflow", then open node "Evaluate". It must return nothing (no alert items). Every check node should show status 200, or 302 for Admin; the text body is in `data`. A manual run does not keep the failure count between runs.
6. Alert test (do it once; it is the only step that proves email works): set "Check Shop" URL to `https://www.vergeo5.com/does-not-exist`, switch the workflow active for four minutes (on n8n 2.x, publish after each change). Expect one `[Convergeo Alert P0] uptime - shop` email, then put the URL back, save, and (on n8n 2.x) publish again, and expect one RECOVERED email. Confirm the URL is restored before leaving it. Deactivate when done.
7. Switch it active. It checks every minute and keeps its state across restarts.
8. Before a planned API restart longer than 3 minutes, expect an alert; the router's mute table does not apply to this workflow.

## Alert router: set the recipients on import (issue 1363 cleanup)

`infra/n8n/ops-alert-router.json` no longer holds any personal address. The three email nodes ("Email Both Operators", "Escalate Email to Backup", "Email Recovered Note") read the recipients from one node, **"Settings (alert addresses)"**, which sits right after both triggers.

- Importing this file into n8n: open "Settings (alert addresses)", replace `REPLACE_WITH_ALERT_EMAIL` with the real address (comma separated for more than one), save, and publish. Until you do, every run fails loudly at that node and no alert goes out, so do not import it over the live router without filling it in.
- The live router is not changed by this file. To move the live router to the same pattern, a person edits it in n8n; nothing here does that.
- A test now fails the build if any top-level workflow `*.json` file in `infra/n8n` carries an address outside vergeo5.com or an unspaced `260` phone number. It does not read `infra/n8n/live/`, the `.md` or `.mjs` files, or numbers written with spaces or dashes, so review those by eye.
- If the placeholder is left in, the failure shows only as a failed run in n8n and nobody is emailed, so run the workflow once after import and check that it finishes.
