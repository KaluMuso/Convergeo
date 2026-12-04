#!/usr/bin/env bash
# Static validation for n8n R2 backup script (#1154). No live Docker/R2 required.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="${ROOT}/infra/scripts/n8n-backup-r2.sh"
CRON="${ROOT}/infra/cron/vergeo5-backup.cron"
RUNBOOK="${ROOT}/docs/ops/backup-runbook-r2.md"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
ok() { printf 'OK: %s\n' "$*"; }

[[ -f "${SCRIPT}" ]] || die "missing ${SCRIPT}"
bash -n "${SCRIPT}" || die "bash -n failed for n8n-backup-r2.sh"

if ! grep -Eq 'n8n-backup-r2|vergeo5-n8n-backup' "${CRON}"; then
  die "vergeo5-backup.cron must schedule the n8n R2 backup script"
fi
if ! grep -q 'n8n/daily' "${RUNBOOK}"; then
  die "backup-runbook-r2.md must document n8n/daily prefix"
fi

# Must not embed secret-shaped literals
if grep -Eq 'postgres(ql)?://[^[:space:]]+:[^[:space:]]+@' "${SCRIPT}"; then
  die "n8n-backup-r2.sh must not embed database URLs"
fi
if grep -q 'BEGIN PRIVATE KEY' "${SCRIPT}"; then
  die "n8n-backup-r2.sh must not embed private keys"
fi

ok "n8n-backup-r2.sh syntax"
ok "cron + runbook reference n8n R2 backups"
printf '\nvalidate-n8n-backup-r2: PASS\n'