#!/usr/bin/env bash
# Build a local batch branch from 4-6 green, unrelated PRs. Does NOT push or merge:
# only the "Merge and deploy" thread pushes and merges (one writer).
# usage: build_batch_branch.sh <batch-name> <pr> <pr> ... (4-6 PRs)
set -euo pipefail
name="${1:?batch name}"; shift
[ "$#" -ge 4 ] && [ "$#" -le 6 ] || { echo "batch must hold 4-6 PRs, got $#" >&2; exit 2; }
repo="${GITHUB_REPOSITORY:-KaluMuso/Convergeo}"
git fetch -q origin master
git checkout -q -B "batch/${name}" origin/master
declare -A touched
for pr in "$@"; do
  json="$(gh api "repos/${repo}/pulls/${pr}")"
  [ "$(jq -r .draft <<<"$json")" = false ] || { echo "#${pr} is a draft" >&2; exit 3; }
  [ "$(jq -r .base.ref <<<"$json")" = master ] || { echo "#${pr} does not target master" >&2; exit 3; }
  jq -e '[.labels[].name]|index("review-approved")' <<<"$json" >/dev/null \
    || { echo "#${pr} lacks review-approved" >&2; exit 3; }
  sha="$(jq -r .head.sha <<<"$json")"
  sc="$(gh api "repos/${repo}/commits/${sha}/status" --jq .state)"
  [ "$sc" = success ] || { echo "#${pr} checks not green (${sc})" >&2; exit 3; }
  # Never batch money/auth/migration/CI-gate PRs: those merge alone with their own words.
  while read -r f; do
    case "$f" in
      supabase/*|.github/*|scripts/ci/*|services/api/app/services/payments*|services/api/app/services/ledger*|services/api/app/services/escrow*|services/api/app/services/payouts*|services/api/app/routers/webhooks_lenco*|services/api/app/core/auth*)
        echo "#${pr} touches ${f}: not batchable (lane 2)" >&2; exit 3;;
    esac
    [ -z "${touched[$f]:-}" ] || { echo "#${pr} and #${touched[$f]} both touch ${f}: not unrelated" >&2; exit 3; }
    touched[$f]="$pr"
  done < <(gh api "repos/${repo}/pulls/${pr}/files" --paginate --jq '.[].filename')
  git fetch -q origin "pull/${pr}/head"
  git merge --no-ff -q -m "batch: include #${pr}" FETCH_HEAD \
    || { git merge --abort; echo "#${pr} conflicts with the batch; drop it" >&2; exit 4; }
done
echo "batch/${name} ready locally with: $*"
echo "Next (Merge and deploy thread only): scripts/secret scan, push branch, open ONE PR 'batch: ${name}', wait for the 10 required checks once, squash-merge, close originals 'included in #N'."
