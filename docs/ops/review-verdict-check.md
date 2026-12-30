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

A PR that changes anything under `supabase/migrations/` (renames included), or
`supabase/config.toml` / `supabase/seed.sql`, **fails** until it carries the label
`staging-pushed`, which only King adds after pushing it to staging (`supabase db push`).
It is checked after `changes-requested` and the gate-change rule, and in addition to
`review-approved` (the label alone never passes). Adding or removing the label re-runs the
check. A push drops `staging-pushed` (like a stale `review-approved`) when the PR touches
those files, so each new head needs a fresh staging push.

`review-approved`, `staging-pushed` and `gate-change-king` only count when the **latest** `labeled`
event for them has actor id `166307644` (King) and **no GitHub App** (`performed_via_github_app` empty):
labels added by Claude or Cursor sessions show actor King but app `claude`/`cursor`, so they are
ignored (the label stays on the PR but does not count). A label added with the Claude in Edge
extension after King's own yes shows as King with no app, so it counts. If the label history
cannot be read, the label is ignored (the check fails).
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

## How the verdict is set

**Only King adds `review-approved`**, from his own GitHub account (or with the Claude in Edge
extension after his yes: that shows as King with no app). A label added through any GitHub App
(Claude, Cursor, Codex, a token held by an agent) is ignored by the gate. Reviewer threads post
their written review as a PR comment, naming the head SHA they reviewed, and then say
"READY FOR LABEL"; King adds the label after the last push he wants approved. An approval applied
before a push is dropped by that push, one applied after it is kept.

`changes-requested` can still be added by anyone with triage access; it always wins.

## Security notes

- **Identity-checked (known limit).** `review-approved` counts only when its latest `labeled`
  event is King's user id with no GitHub App. Residual: a personal token of King's still looks
  like King; keep it out of agents. `changes-requested` is still open to anyone with triage.
- `actions/checkout@v7` (tag, as in ci.yml) is used; the job holds `issues: write` and
  `pull-requests: write`. Residual: a PR workflow could post its own check named
  "Review verdict"; pin the required check to the GitHub Actions app in the ruleset.
- Trigger is `pull_request` (GitHub restricts `pull_request_target` on public repos; every
  run was a `startup_failure`). The gate SCRIPT is checked out from the repository's default branch (never from the PR, and not from the PR's recorded base commit, which can be old),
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
