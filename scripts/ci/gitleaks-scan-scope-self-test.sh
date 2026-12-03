#!/usr/bin/env bash
# Prove the CI scan scope: a leak on the PR head or on master is caught, a leak
# on an unrelated branch is not scanned. Secrets are assembled at runtime from
# split literals (the AWS documentation example key), never stored contiguously.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CONFIG="${ROOT}/.gitleaks.toml"
BIN="${GITLEAKS_BIN:-gitleaks}"
command -v "$BIN" >/dev/null 2>&1 || { echo "scan-scope self-test: gitleaks not found" >&2; exit 2; }

W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
key_id="$(printf '%s%s' 'AK' 'IAABCDEFGHIJKLMNOP')"
key_secret="$(printf '%s/%s%s' 'wJalrXUtnFEMI' 'K7MDENG' 'bPxRfiCYEXAMPLEKEY')"
plant() { printf 'AWS_ACCESS_KEY_ID=%s\nAWS_SECRET_ACCESS_KEY=%s\n' "$key_id" "$key_secret" >"$1"; }

r="$W/repo"; git init -q -b master "$r"; cd "$r"
git config user.email "ci-self-test@vergeo5.local"; git config user.name "CI Self-Test"
echo base >base.txt; git add .; git commit -qm base
git checkout -qb stale-leaky; plant stale.env; git add .; git commit -qm "plant on unrelated branch"
git checkout -q master; git checkout -qb pr-clean; echo x >x.txt; git add .; git commit -qm "clean pr"
clean_head="$(git rev-parse HEAD)"
git checkout -q master; git checkout -qb pr-leaky; plant pr.env; git add .; git commit -qm "plant on pr"
leaky_head="$(git rev-parse HEAD)"
git checkout -q master
git update-ref refs/remotes/origin/master master
git update-ref refs/remotes/origin/stale-leaky stale-leaky

scan() { # <log-opts> -> exit code
  set +e
  "$BIN" detect --source . --config "$CONFIG" --no-banner --redact=100 --log-opts "$1" >/dev/null 2>&1
  local rc=$?; set -e; echo "$rc"
}
expect() { # <name> <expected> <log-opts>
  local got; got="$(scan "$3")"
  [ "$got" = "$2" ] || { echo "scan-scope self-test FAILED: $1 exit ${got}, expected $2" >&2; exit 1; }
  echo "scan-scope self-test OK: $1 (exit=$got)"
}
expect "clean PR ignores leaky unrelated branch" 0 "${clean_head} refs/remotes/origin/master"
expect "leak in PR commits is caught"            1 "${leaky_head} refs/remotes/origin/master"
# Default behaviour (all refs) would have flagged the unrelated branch: the control.
expect "control: all-refs scan sees unrelated leak" 1 "--all"
# A leak that reached master is still caught on every PR.
git checkout -q master; git merge -q --no-ff stale-leaky -m "leak reaches master" >/dev/null
git update-ref refs/remotes/origin/master master
expect "leak on master is caught for a clean PR" 1 "${clean_head} refs/remotes/origin/master"
