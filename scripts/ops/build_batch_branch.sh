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
# Required check names come from the live master ruleset, not a hardcoded list.
mapfile -t required < <(gh api "repos/${repo}/rules/branches/master" \
  --jq '.[]|select(.type=="required_status_checks")|.parameters.required_status_checks[].context')
[ "${#required[@]}" -gt 0 ] || { echo "could not read required checks" >&2; exit 2; }
scope="$(dirname "$0")/../ci/detect_ci_scope.py"
for pr in "$@"; do
  json="$(gh api "repos/${repo}/pulls/${pr}")"
  [ "$(jq -r .draft <<<"$json")" = false ] || { echo "#${pr} is a draft" >&2; exit 3; }
  [ "$(jq -r .base.ref <<<"$json")" = master ] || { echo "#${pr} does not target master" >&2; exit 3; }
  jq -e '[.labels[].name]|index("review-approved")' <<<"$json" >/dev/null \
    || { echo "#${pr} lacks review-approved" >&2; exit 3; }
  sha="$(jq -r .head.sha <<<"$json")"
  runs="$(gh api "repos/${repo}/commits/${sha}/check-runs?per_page=100" --paginate --jq '.check_runs[]|{id,name,status,conclusion}' | jq -s 'group_by(.name)|map(max_by(.id))')"
  for ctx in "${required[@]}"; do
    # Only the NEWEST run per check name counts (a rerun failure must not hide behind an older success).
    # Review verdict is evaluated on the batch PR itself; the rest must be green here.
    [ "$ctx" = "Review verdict" ] && continue
    jq -e --arg c "$ctx" '[.[]|select(.name==$c and .status=="completed" and (.conclusion=="success" or .conclusion=="skipped" or .conclusion=="neutral"))]|length>0' <<<"$runs" >/dev/null \
      || { echo "#${pr}: required check '${ctx}' is not green on ${sha:0:8}" >&2; exit 3; }
  done
  files="$(gh api "repos/${repo}/pulls/${pr}/files" --paginate --jq '.[].filename')"
  # Never batch money/auth/RLS/migration/CI-gate PRs (same patterns as the CI tier script).
  if ! bad="$(python3 "$scope" --lane2 <<<"$files")"; then
    echo "#${pr} touches lane 2 files, not batchable: ${bad}" >&2; exit 3
  fi
  while read -r f; do
    [ -z "${touched[$f]:-}" ] || { echo "#${pr} and #${touched[$f]} both touch ${f}: not unrelated" >&2; exit 3; }
    touched[$f]="$pr"
  done <<<"$files"
  git fetch -q origin "pull/${pr}/head"
  git merge --no-ff -q -m "batch: include #${pr}" FETCH_HEAD \
    || { git merge --abort; echo "#${pr} conflicts with the batch; drop it" >&2; exit 4; }
done
echo "batch/${name} ready locally with: $*"
echo "Next (Merge and deploy thread only): scripts/secret scan, push branch, open ONE PR 'batch: ${name}', wait for the 10 required checks once, squash-merge, close originals 'included in #N'."
