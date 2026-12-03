#!/usr/bin/env bash
# Read-only guard (#1091 / Q1-003): staging schema_migrations must match the
# supabase/migrations tree at the checked-out commit before application deploy
# proceeds (especially when skip_migrate left the ledger unchanged).
#
# Requires:
#   SUPABASE_DB_URL or STAGING_SUPABASE_DB_URL (session pooler DSN)
# Optional:
#   MIGRATIONS_DIR — defaults to supabase/migrations
#
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MIGRATIONS_DIR="${MIGRATIONS_DIR:-${REPO_ROOT}/supabase/migrations}"
REMOTE_VERSIONS_FILE="${REMOTE_VERSIONS_FILE:-/tmp/staging-migration-sync-remote.txt}"

DB_URL="${SUPABASE_DB_URL:-${STAGING_SUPABASE_DB_URL:-}}"
if [ -z "${DB_URL}" ]; then
  echo "::error::STAGING_MIGRATION_SYNC — SUPABASE_DB_URL or STAGING_SUPABASE_DB_URL is required" >&2
  exit 1
fi

if ! command -v psql >/dev/null 2>&1; then
  echo "::error::STAGING_MIGRATION_SYNC — psql is required" >&2
  exit 1
fi

bash "${REPO_ROOT}/scripts/ci/check-db-reachable.sh"

psql "${DB_URL}" -v ON_ERROR_STOP=1 -tA -c \
  'SELECT version FROM supabase_migrations.schema_migrations ORDER BY version' \
  > "${REMOTE_VERSIONS_FILE}"
if [ ! -s "${REMOTE_VERSIONS_FILE}" ]; then
  echo "::error::STAGING_MIGRATION_SYNC — remote schema_migrations ledger is empty or unreadable" >&2
  exit 1
fi

set +e
reconcile_out="$(
  python3 "${REPO_ROOT}/scripts/ci/reconcile_staging_migrations.py" \
    --migrations-dir "${MIGRATIONS_DIR}" \
    --remote-versions-file "${REMOTE_VERSIONS_FILE}" 2>&1
)"
reconcile_rc=$?
set -e

if [ "${reconcile_rc}" -ne 0 ]; then
  echo "${reconcile_out}" >&2
  echo "::error::STAGING_MIGRATION_SYNC — staging database is not migration-synced with this commit's supabase/migrations. Re-run deploy with skip_migrate=false or apply pending migrations to staging before deploying application code (issue #1091)." >&2
  exit 1
fi

printf '%s\n' "${reconcile_out}"