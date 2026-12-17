# Batch merge procedure

King 16 Dec 2026: speed up merges without admin bypasses or paid runners.
Only the "Merge and deploy" thread pushes and merges. Other threads prepare and report.

## Who may be batched

4-6 PRs that are all of: ready (not draft), target `master`, label `review-approved`, required check runs green (read from the master ruleset),
touching **different files**, and NOT lane 2 (money, auth, RLS, migrations, CI gates, flags, Lenco, payout switches).
Lane 2 PRs keep their individual merge words. `scripts/ops/build_batch_branch.sh` enforces these rules.

## Steps

1. Merge-and-deploy picks the candidates (oldest green first) and runs
   `scripts/ops/build_batch_branch.sh <name> <pr> <pr> <pr> <pr> [<pr> [<pr>]]`.
   It stops on any draft, red, unlabelled, lane 2, overlapping or conflicting PR; drop that PR and rerun.
2. Run gitleaks, then push `batch/<name>` and open ONE PR titled `batch: <name>` listing every PR number.
   Open it as DRAFT, then mark ready (new work is never marked ready and merged in the same step).
3. Wait once for the required checks (path filters below keep this short for light batches).
4. Squash-merge the batch PR. Comment `included in #<batch>` on each original and close it (never delete branches).
5. If a batch check fails, bisect: drop the last-added PR, rebuild, retry. The dropped PR goes back to the queue alone.
6. Merge-and-deploy then verifies master CI on the new tip before the next batch.

Batches pay the queue cost once instead of 4-6 times; with `strict` off, this also avoids "behind" re-runs.

## Path filters (no bypass)

`scripts/ci/detect_ci_scope.py` decides tiers on PRs; every required check still reports (skipped jobs count as pass).

- docs-only: JS lint only.
- test-only (unit tests only: never `_db`/`_pg`/authz-matrix files or any test file ci.yml names) or copy-only (i18n `messages/*.json`): security gates, RLS matrix, migration replay, typegen, real-stack and Lighthouse skipped.
- anything touching CI, money, auth or migrations runs everything.
  Master pushes and the nightly 02:17 UTC run always run every tier. `deploy-production.yml` refuses to deploy unless the deploy SHA has its own finished, green master push run
  (running, missing or cancelled blocks) and the newest finished master/nightly run is green
  (`scripts/ci/require_green_master.py`); there is no override input.
