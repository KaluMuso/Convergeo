# Release automation: one Approve

Status: DESIGN (20 Dec 2026). Nothing here is built yet. Build order is in section 8.
Goal: next Sunday's release is done with only King's Approve clicks.

## 1. King's one-page runbook

**What you click**

1. Actions → "Release cut" → Run workflow (from `master`). Leave `sha` empty for the newest green master commit, or paste a 40-character SHA. It creates `release/pilot-N` and prints the link. Then Actions → "Release" → Run workflow, and in "Use workflow from" pick that `release/pilot-N` branch (the production environment only accepts `release/*`, and the run's ref decides that). Pick `mode`: `dry-run` (default) or `release`. Leave `allow_destructive_migrations` off.
2. Wait for the **Plan** job. Open its summary. It shows: the SHA and the PRs in it, the pending prod migrations (file names, plus a red line for anything that drops, renames or rewrites data), the previous API image and Vercel deployment ids (the rollback targets), and the n8n workflows that changed.
3. Click **Review deployments → production → Approve** (only you can), once. Nothing touches prod before this click, and this one click covers the whole run including an automatic rollback if something fails.
4. Watch the run. It goes: backup → migrations → API blue/green → health gate → Vercel promote → smoke → notify. You do nothing else.
5. n8n changes wait for a second, separate Approve ("n8n activate"), so you can approve code now and automations later.

**What it shows when done:** a summary with the SHA, "Deployed" or "Rolled back", health and smoke results, links to the run, and the same text posted to #king-decisions and emailed to Duet.

**How to roll back**

- Automatic: if the API health gate or smoke fails after the API switch, the run flips back to the previous container by itself and promotes nothing. You get "Rolled back" in the summary.
- Manual API: Actions → "Release" → mode `rollback`, `sha` = the previous SHA shown in the last summary, dispatched from that SHA's `release/pilot-*` branch. Same single Approve click.
- Manual web: Actions → "Release" → `rollback` also re-promotes the recorded Vercel deployment ids (Vercel Instant Rollback stays available as a fallback).
- Migrations are additive and are never rolled back (rule in `CLAUDE.md`).

## 2. Workflow shape

New file `.github/workflows/release.yml`, `workflow_dispatch` only, GitHub-hosted runners, no self-hosted runner. One concurrency group `release`.

| Job       | Environment                                                      | Secrets                                | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| --------- | ---------------------------------------------------------------- | -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `plan`    | `production-readonly`                                            | read-only DB URL, Vercel read token    | Resolves the SHA, checks master CI is green for it (reuses `scripts/ci/require_green_master.py`), creates or confirms `release/pilot-N` (see 3), lists pending prod migrations by diffing `supabase/migrations` against the prod ledger (read-only DB URL, see 4), runs the additive check, writes the approval summary. In `dry-run` it stops here.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `release` | `production` (the Approve click happens when this job starts)    | all prod secrets                       | One job, so one approval covers everything and recovery needs no second click (GitHub asks for approval per job that references the environment). Ordered steps: **backup** (forced-command `backup`, confirm in R2) → **migrate** (`supabase db push` for the listed files only, using `SUPABASE_ACCESS_TOKEN`, `PROD_DB_PASSWORD`) → **deploy-api** (SSH forced command, see 5; health gate) → **promote-web** (`scripts/ops/vercel_promote.sh` customer, vendor, admin in that order, previous ids recorded first) → **smoke** (`verify_live.sh` and `prod_smoke_pilot.sh`, expected SHA = release SHA). Steps after `migrate` run with an `if: failure()` **rollback** step in the same job: API back to the recorded previous SHA, web back to the recorded previous ids. Rollback never runs migrations. If `migrate` itself fails nothing else runs. |
| `notify`  | `production-notify` (no reviewer; Slack and Resend secrets only) | `SLACK_BOT_TOKEN`, Resend key for Duet | `needs: [plan, release]`, `if: always()`. Posts the summary to #king-decisions and emails Duet. Always runs.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |

The existing `deploy-production.yml` and `promote-production-frontends.yml` stay as the manual fallback until one release has gone through `release.yml`, then they are retired in a follow-up PR.

## 3. Branch and environment rules

- Environment `production`: required reviewer King, `prevent self-review` off (he is the only reviewer), deployment branches limited to `release/*`. All prod secrets live only in this environment. The `plan` job needs no prod secrets except a read-only DB URL, which is its own environment secret on a second environment `production-readonly` (no reviewer, branch rule `release/*` and `master`), so the summary can be built before the Approve.
- A GitHub run's ref is fixed when it starts, so a run started from `master` can never satisfy a `release/*` environment rule. The branch is therefore cut by a separate small workflow, `release-cut.yml` (dispatch from `master`, `contents: write`, no prod secrets, no environment). It checks master CI is green for the SHA, creates `release/pilot-N` (N = highest existing + 1) through the GitHub API (`git/refs`) and prints the dispatch link. `release.yml` then refuses `mode=release` and `mode=rollback` unless `github.ref` is `release/pilot-*` and `github.sha` equals the SHA it plans. `mode=dry-run` is the one exception: it may start from `master` or any `release/pilot-*`, runs only `plan` against `production-readonly`, and never reaches the `production` job. The existing deploy guard (`production_deploy_identity.py`, #1609) already accepts `release/pilot-*`. If branch creation by the workflow token is blocked by the ruleset, King adds a bypass for `github-actions` on `release/*` once, or creates the branch himself as today; `release.yml` works the same either way.
- Dry-run uses the same jobs with every write step replaced by an echo, and runs from `master` against `production-readonly`, so it can be tried any time with no Approve.

## 4. Migration step and the additive check

- Pending list: `supabase migration list --db-url <readonly>` compared with files in `supabase/migrations`. Fails if prod has migrations the repo lacks, **except in `mode=rollback`**: a rollback checks out an older SHA that lacks migrations a later release applied, so rollback planning skips the latest-master CI verdict (a red master must never block recovery; instead it requires that the target SHA is a previously released one, meaning it has its own successful `ci.yml` push run and an earlier successful `release.yml` run or a `release/pilot-*` branch), the ledger check, the additive check and the migrate and backup steps entirely (migrations stay applied; old code runs on the newer additive schema). Rollback still needs the single Approve and still runs the health gate and smoke.
- Additive check: new script `scripts/ci/check_additive_migrations.py` scans each pending file (comments stripped) for `DROP TABLE|COLUMN|SCHEMA|TYPE|FUNCTION|POLICY` (policy and function drops allowed only with `CREATE OR REPLACE`/re-create in the same file), `RENAME`, `ALTER COLUMN ... TYPE`, `TRUNCATE`, `DELETE FROM` and `UPDATE` without a `WHERE` on a non-seed table, `SET NOT NULL` without a default. A hit fails `plan` unless the run input `allow_destructive_migrations` is true, and the summary names the file and line. It is a tripwire, not a proof; King still reads the list. Known limits (shipped in #1851, eleven Codex rounds of parser edge cases fixed): it is a lexical scan, not a SQL parser, so SQL built as a string inside `EXECUTE` is blanked and not scanned, and exotic syntax it does not recognise fails open. Statements it cannot classify are not blocked, which is why the human read stays mandatory.
- `db push` runs from the `release/pilot-N` checkout, so the files pushed are exactly the files in the SHA. Staging must already carry them (the `staging-pushed` label stays as a fallback only once #1831/#1832 are merged and `push-staging.ps1` is the normal path).
- Backup runs before migrate, in the same approval. If `migrate` fails, nothing else runs.

## 5. API blue/green over SSH

- On the prod host, a dedicated key in `authorized_keys` with `command="/root/redeploy-api-bluegreen.sh-wrapper",no-pty,no-port-forwarding,no-agent-forwarding,no-X11-forwarding,from="<GitHub Actions ranges not possible>"`. GitHub-hosted IPs are not fixed, so source restriction is not used; the forced command is the control. The wrapper reads `$SSH_ORIGINAL_COMMAND`, accepts only `deploy <40-hex-sha>`, `rollback <40-hex-sha>`, `backup`, `status`, and calls `/root/redeploy-api-bluegreen.sh <SHA>`. Anything else exits 2.
- The wrapper script and its `authorized_keys` line are written by King or the merge thread on the host; this repo only holds a copy for review at `infra/scripts/release-ssh-wrapper.sh` plus the installation steps in this doc's appendix. The workflow cannot edit the host.
- Health gate (in the workflow, from the runner): `https://api.vergeo5.com/fingerprint` reports the SHA and the prod project ref (`production_deploy_identity.py fingerprint`), `/readyz` 200, anonymous call to a protected route returns 401, `PAYOUTS_ENABLED=false` reported by the fingerprint or a read-only status call, five consecutive passes over 60 seconds.
- Auto-rollback: the blue/green script keeps the previous container. `rollback <prev-sha>` flips Caddy back. The workflow records the previous SHA from `/fingerprint` before the deploy.
- Env changes (new keys in `/root/vergeo5-api.env`) are never made by the workflow. If a release needs one, the `plan` summary lists it from a `release-notes` file in the PR set and King does it before Approve.

## 6. Vercel promote

Reuse `scripts/ops/vercel_promote.sh` (REST, no CLI, has `--dry-run`). Needs: the READY production-target deployment of each project for the SHA. Master is the Vercel Production Branch, so those builds exist before the Approve, but they are only built, not live, because King's rule is that Vercel auto-assign of production domains is OFF (see the 17 Dec runbook: "built, NOT promoted"). That setting is load-bearing: `plan` reads each project's `autoAssignCustomDomains` setting through the Vercel API and fails with a clear message if it is on, so "nothing is live before Approve" is checked, not assumed. The remaining exposure is a frontend built for a new API running against the old API for the minutes between the API switch and the promote; promote runs only after the API health gate, and releases must keep API changes backward compatible with the previous web build (already the additive rule). Not every release has all three builds: each app's `vercel.json` runs `turbo-ignore` (see `docs/ops/vercel-ignored-builds.md`), so a docs-only, API-only or single-app release leaves some projects without a deployment for the SHA, and `vercel_promote.sh` needs an exact SHA match. `plan` therefore lists, per project, whether a READY deployment for the SHA exists. For each missing one, the first step of the `release` job (before backup, so before any production write that matters) creates a forced production-target build of that SHA through the Vercel API (`POST /v13/deployments` with `gitSource` ref = the release SHA, built but not assigned domains) and waits for READY; if the build fails the run stops there with nothing changed. The Vercel token in `production` therefore needs deploy-create rights; the read token in `production-readonly` does not. Order: customer, vendor, admin, one at a time, probe after each (`scripts/ops/probe-frontends.sh`). Previous deployment ids are recorded before promote and used for rollback.

## 7. n8n as code

- Source of truth: `infra/n8n/*.json` in the repo. One workflow per file, `active: false` in the file. A new file `infra/n8n/activation.json` lists, per workflow, `desired_active: true|false` and the file hash. That list is what King approves.
- Separate workflow `.github/workflows/n8n-activate.yml`, `workflow_dispatch`, environment `production-n8n` (King required reviewer). Input: SHA (default the last released SHA). It calls the n8n REST API with an API key stored in that environment: for each changed workflow, import or update by name, then set active as `activation.json` says. A dry-run prints the diff (added, changed, activated, deactivated) in the approval summary.
- It never reads, writes or lists credential values. Workflow JSON references credentials by name only; a check fails the run if a file contains a literal token, key or `credentials` block with an id not on an allow-list of names. Credential creation stays a manual step in the n8n UI by King.
- Backup first: it exports the current prod workflows through the n8n API to an artifact, and then runs the existing n8n backup script (`/usr/local/bin/vergeo5-n8n-backup`) before changing anything. That script is reached over SSH with a **second, separate key** stored only in `production-n8n`, whose `authorized_keys` line uses a different forced-command wrapper that accepts only `n8n-backup` (the release key's wrapper accepts only `deploy`, `rollback`, `backup`, `status` and cannot run it, and the n8n key cannot deploy). If the backup step fails, activation stops. Rollback = re-import the exported file (mode `rollback`).
- Money-moving workflows (payouts, refunds, reconciliation writers) cannot be flipped to active by this job unless the `activation.json` entry carries `money_ack: "<King initials + date>"`; the job refuses otherwise. This preserves the existing rule that King flips those himself.
- Decided by King (20 Dec): GitHub may call the n8n API with a key stored only in the `production-n8n` environment, and money-moving workflows need his explicit acknowledgement (`money_ack`) before activation. If the n8n API turns out to be Access-protected, a service token goes in the same environment.

## 8. Feature flags (item 4)

Finish #1307 (admin flag toggles with grouped flags and a confirm dialog on money flags, plus the existing audit log). Add to it, if not already there: a required typed reason, the audit row showing who, old value, new value, timestamp. Env stays for kill switches: `WHATSAPP_SEND_ENABLED`, `WHATSAPP_PROD_ALLOWLIST`, `PAYOUTS_ENABLED`, `PROD_OUTBOUND_*`. These stay out of the admin console on purpose and are changed by King on the host. #1307 is a separate PR (UI, Cursor/Codex), not part of the release workflow.

## 9. Build plan (separate draft PRs, each reviewed by Codex)

1. Docs: this file.
   1b. `release-cut.yml` (cut `release/pilot-N`, no secrets).
2. `scripts/ci/check_additive_migrations.py` plus tests (fixtures: add column, drop column, rename, UPDATE without WHERE, comments).
3. `release.yml` in dry-run-only form: plan job, summary, branch creation, no prod jobs. Tested with `act`-style lint and a real dry-run from a branch.
4. Release write jobs (backup, migrate, deploy-api, promote-web, smoke, rollback, notify) behind `mode=release`, plus the SSH wrapper copy and install steps. Needs King's host work and secrets before it can run; a `gate-change-king` PR.
5. `n8n-activate.yml` plus `activation.json` and the credential-leak check.
6. #1307 flag console finish.
7. Retire the old two deploy workflows after one successful release.

Each of 3 to 5 touches `.github/workflows/**` or deploy scripts, so each needs `gate-change-king` and Codex.

## 10. What King does once (not automatable)

- Create four environments with these separate policies:
  - `production`: required reviewer King; deployment branches `release/*` only; all prod secrets, including the Vercel token with deploy-create rights.
  - `production-n8n`: required reviewer King; deployment branches `release/*` and `master`; the n8n API key and the separate `n8n-backup`-only SSH key (see 7).
  - `production-readonly`: no reviewer; deployment branches `release/*` and `master` (dry-runs start from master); read-only DB URL and Vercel read token only.
  - `production-notify`: no reviewer; deployment branches `release/*` and `master`; Slack and Resend secrets only.
- Install two forced-command keys and wrappers on the prod host: the release key (`deploy`, `rollback`, `backup`, `status`) and the n8n key (`n8n-backup` only).
- Allow `github-actions` to create `release/*` refs (ruleset bypass), or create `release/pilot-N` himself as today.
- Add `gate-change-king` on the workflow PRs.

## 11. Risks and limits

- A workflow can only be trusted as much as its repo: anyone who can merge to `release/*` can change what an Approve runs. Mitigate with `release/*` protected, `.github/**` under CODEOWNERS for King, and the existing rule that `.github/**` PRs need `gate-change-king`.
- The Approve covers the whole run at one SHA; nothing in the run reads a different SHA than the one shown in the summary (the SHA is a job output, never re-resolved).
- Auto-rollback covers the API and web. It does not undo migrations or n8n changes; both are additive and the n8n job has its own rollback.
- First runs should be `dry-run`, then a real run on a no-op SHA (docs only), before relying on it for a real release.
