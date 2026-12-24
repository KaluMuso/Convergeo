# "Review verdict" required check

A required GitHub status check named **Review verdict** that makes the independent
review a real merge gate instead of a PR comment.

| PR state                                 | Check                                                         |
| ---------------------------------------- | ------------------------------------------------------------- |
| has label `changes-requested`            | **fails** (wins over everything, even with `review-approved`) |
| has label `review-approved`, not a draft | **passes**                                                    |
| anything else (no verdict yet, draft)    | **fails**                                                     |

A push to the PR branch (`synchronize`) **removes `review-approved`**, so every new head
needs a fresh verdict. `changes-requested` is not removed by a push: the reviewer clears
it after re-reviewing. The check re-runs on `opened`, `reopened`, `synchronize`,
`labeled`, `unlabeled`, `ready_for_review` and `converted_to_draft`.

Files: `.github/workflows/review-verdict.yml`, `scripts/ci/review_verdict.py`,
`scripts/ci/test_review_verdict.py` (the workflow runs the unit tests first).

## Migration gate: `staging-pushed`

> **Moved (see "Staging migrations check" below).** Review verdict no longer fails a PR for lacking
> `staging-pushed`; the required check **Staging migrations** enforces it. Review verdict still drops
> a stale `staging-pushed` on a new head and only trusts King's own label.

Original rule: a PR that changes anything under `supabase/migrations/` (renames included), or
`supabase/config.toml` / `supabase/seed.sql`, needs the label
`staging-pushed`, which only King adds after pushing it to staging (`supabase db push`).
It is checked after `changes-requested` and the gate-change rule, and in addition to
`review-approved` (the label alone never passes). Adding or removing the label re-runs the
check. A push drops `staging-pushed` (like a stale `review-approved`) when the PR touches
those files, so each new head needs a fresh staging push.

`staging-pushed` and `gate-change-king` only count when the **latest** `labeled` event for
them has actor id `166307644` (King) and **no GitHub App** (`performed_via_github_app` empty):
labels added by Claude sessions show actor King but app `claude`, so they are ignored.
Residual risk: a personal token of King's still looks like King; the real cure is a
dedicated machine account for automation.

Stale labels: `review-approved`, `staging-pushed` (migration PRs) and `gate-change-king`
(gate PRs) are dropped when applied before the moment the head first existed, on **every**
event (so a cancelled `synchronize` run cannot leave a stale label). That moment is the max of
the head commit's committer date, the earliest `pull_request` run of this workflow for the head
SHA, the latest force-push event, and (on `synchronize`) this run's start. The committer date
can be back-dated, so the run record and force-push event back it up. If the commit date or the
run record is unknown (empty `PR_HEAD_SHA`, failed lookup, no run), labels are treated as
stale. The workflow no longer cancels in-progress runs.

## Staging migrations check (required, runs from master)

Workflow `.github/workflows/staging-migrations.yml` runs on `workflow_run` of "Review verdict", so GitHub
uses the **default branch's** copy of the workflow, never the PR's. It checks out only master's
`scripts/ci`, never PR code, and only reads PR metadata through the API. It is the only place the secret
`STAGING_MIGRATIONS_RO_DB_URL` exists. It posts a check run named **Staging migrations** on the head SHA.

Passes when: the PR has no database files; or every database file is a newly *added*
`supabase/migrations/<14 digits>_name.sql` whose version is already in staging's
`supabase_migrations.schema_migrations` **and** whose statements match what staging applied (exact SQL text,
ignoring only CRLF and outer whitespace, compared with the `statements` column rebuilt two ways; any other
difference falls back to your label, so it can be stricter than needed until verified on a real PR), so a migration edited after
its staging push fails; or the PR has `staging-pushed` applied by King himself (no App,
not stale). Edited/renamed/removed migrations, `config.toml`, `seed.sql`, an unreachable DB, a missing secret
or a URL that is not staging-only fail closed. Prod is never contacted. Workflow and script edits need
`gate-change-king` (they are in the gate paths).

**One-time setup (King):**
1. Staging SQL editor only:
   ```sql
   create role gate_ro login password '<long random>'
     nosuperuser nocreatedb nocreaterole noinherit connection limit 3;
   alter role gate_ro set default_transaction_read_only = on;
   alter role gate_ro set statement_timeout = '10s';
   grant usage on schema supabase_migrations to gate_ro;
   grant select on supabase_migrations.schema_migrations to gate_ro;
   -- verify: exactly one row (schema_migrations, SELECT) and 0 memberships
   select table_schema, table_name, privilege_type
     from information_schema.role_table_grants where grantee = 'gate_ro';
   select count(*) from pg_auth_members where member = 'gate_ro'::regrole;
   ```
2. Staging > Connect > **Session pooler** URI (runners are IPv4-only), user `gate_ro.iyasmrmbcrvlfxpzescb`.
3. GitHub secret `STAGING_MIGRATIONS_RO_DB_URL` = that URI (repository secret, Actions).
4. Add `gate-change-king` to the PR, merge it, then in the master ruleset add **Staging migrations**
   (source: GitHub Actions) as a required check. Until a PR has run the workflow once the check shows
   "expected"; `workflow_run` only fires from master, so the first real run is the first PR after merge.
5. Residual risk: a PR workflow could post a check with the same name; pin the required check to the
   GitHub Actions app. Same trust level as forging `review-approved` today.

## Staging push script

**Script (King, PowerShell 7):** `pwsh scripts/ops/push-staging.ps1 <PR#>` from inside your clone.
It fetches the PR into a temp worktree, links it to STAGING only (`iyasmrmbcrvlfxpzescb`; the prod ref
is hard-refused), copies in migrations staging has but the branch lacks (searched across all commits in
the repo), shows `supabase migration list` and `db push --dry-run`, asks **Y/N**, pushes (the CLI's own prompt
is answered with `--yes` only after your Y), checks the PR head is still the commit it fetched, then runs
`gh pr edit <PR#> --add-label staging-pushed`, re-runs the latest completed Review verdict run, and
deletes the worktree (also on N or on failure). It uses your own `gh` login, which is what makes the
label count as King's (an App token is ignored by the gate). Needs `supabase login` and `gh auth login`
once. If nothing is pending it never labels by itself: it lists the PR's migration files, says only
version numbers were compared (not file content), and asks first. It stops if it cannot read the
`supabase migration list` table, and before labelling it checks that every migration file the PR adds
or changes is listed on staging. It needs PowerShell 7 (`pwsh`); Windows' built-in PowerShell 5.1 stops at once with the install command (`winget install --id Microsoft.PowerShell`) and does nothing else. The staging DB password comes from `$env:SUPABASE_DB_PASSWORD` or a hidden prompt (never stored).

## How reviewer threads set the verdict

Run these as the reviewer (a Claude GitHub App or King's token; labels added by the
workflow's own `GITHUB_TOKEN` do not trigger runs, labels added by an App or a person do).
Apply the label **after** the last push you reviewed: an approval applied before a push is
dropped by that push, one applied after it is kept.

```bash
R=KaluMuso/Convergeo; N=<pr number>
# approve this head
gh api -X POST repos/$R/issues/$N/labels -f 'labels[]=review-approved'
gh api -X DELETE repos/$R/issues/$N/labels/changes-requested 2>/dev/null || true

# request changes
gh api -X POST repos/$R/issues/$N/labels -f 'labels[]=changes-requested'
gh api -X DELETE repos/$R/issues/$N/labels/review-approved 2>/dev/null || true
```

Reviewer rule of thumb: post the written review as a PR comment first, then set the
label, and always say which head SHA was reviewed.

## Security notes

- **Label-based, not identity-based (known limit).** Anyone with triage or write access can
  add `review-approved` and pass the check; the rule is only as strong as who can label.
  GitHub has no per-label permission, so keep write/triage access to the people and Apps
  that are allowed to review. If that is not enough later, the next step is to make the
  script check the actor of the latest `labeled` event against an allow-list (a repo
  variable) or to also require a non-author Review. Not done in this PR.
- `actions/checkout@v7` (tag, as in ci.yml) is used; the job holds `issues: write` and
  `pull-requests: write`. Residual: a PR workflow could post its own check named
  "Review verdict"; pin the required check to the GitHub Actions app in the ruleset.
- Trigger is `pull_request` (GitHub restricts `pull_request_target` on public repos; every
  run was a `startup_failure`). The gate SCRIPT is checked out from the PR's base commit,
  and the script fails any PR that changes `.github/workflows/review-verdict.yml` or
  `scripts/ci/review_verdict*` (renames included) unless it carries `gate-change-king`
  (King only). The workflow YAML itself is read from the PR merge commit, so this rule is
  the control for edits to it; also keep write access limited.
- Dependabot PRs get a read-only token there, so the label cannot be removed on a push;
  the run then treats the approval as stale for that run and logs a warning. Re-apply the
  label after reviewing the new head.
- A new head that races a reviewer: the label is kept only if its `labeled` event is
  newer than the push run's start time.

## One-time ruleset changes (King, after this PR merges)

1. GitHub > Settings > Rules > Rulesets > the `master` ruleset: add **Review verdict**
   (source: GitHub Actions) to _Require status checks to pass_.
2. Remove the admin/Repository-admin **bypass** from that ruleset so the check cannot be
   skipped.
3. Open PRs created before the merge have no Review verdict run yet. Trigger one by
   adding and removing any label, for example:
   `for n in $(gh pr list -R KaluMuso/Convergeo --json number --jq '.[].number'); do gh api -X POST repos/KaluMuso/Convergeo/issues/$n/labels -f 'labels[]=review-approved' >/dev/null; gh api -X DELETE repos/KaluMuso/Convergeo/issues/$n/labels/review-approved >/dev/null; done`
   (this leaves the verdict absent, i.e. failing, until a real review labels it).
