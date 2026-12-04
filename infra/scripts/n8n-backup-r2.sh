#!/usr/bin/env bash
# Encrypted n8n state backup -> Cloudflare R2 (#1154).
#
# Captures:
#   1) SQLite database (n8n credentials + execution history), via sqlite3 .backup
#   2) Workflow JSON export (n8n CLI) for human-readable recovery / drift audit
#
# Usage: n8n-backup-r2.sh manual|daily
#
# Host wiring (names only — values on the server, never in git):
#   BACKUP_ENV_FILE     R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_BUCKET
#   BACKUP_PUBLIC_KEY   founder GPG public key
#   BACKUP_GPG_FPR      recipient fingerprint
#   N8N_COMPOSE_DIR     directory with docker-compose.yml (default /root/vergeo5/infra)
#   N8N_COMPOSE_SERVICE docker compose service name (default n8n)
#
# Exit: 0 ok, 1 backup failure, 2 usage / missing config
set -euo pipefail
umask 077

KIND="${1:-daily}"
case "$KIND" in manual | daily) ;; *) echo "usage: $0 manual|daily" >&2; exit 2 ;; esac

BACKUP_ENV_FILE="${BACKUP_ENV_FILE:-/root/vergeo5-backup.env}"
BACKUP_PUBLIC_KEY="${BACKUP_PUBLIC_KEY:-/root/vergeo5-backup-public.asc}"
LOCAL_DIR="${N8N_BACKUP_LOCAL_DIR:-/var/backups/vergeo5-n8n}"
MIN_SQLITE_BYTES="${N8N_BACKUP_MIN_BYTES:-4096}"
MIN_EXPORT_BYTES="${N8N_EXPORT_MIN_BYTES:-256}"
GNUPGHOME="${BACKUP_GNUPGHOME:-/root/.gnupg-vergeo5-backup}"
N8N_COMPOSE_DIR="${N8N_COMPOSE_DIR:-/root/vergeo5/infra}"
N8N_COMPOSE_SERVICE="${N8N_COMPOSE_SERVICE:-n8n}"
N8N_SQLITE_PATH="${N8N_SQLITE_PATH:-/home/node/.n8n/database.sqlite}"
FPR="${BACKUP_GPG_FPR:?BACKUP_GPG_FPR must be set (public key fingerprint)}"
export GNUPGHOME

envget() { grep -m1 -E "^$2=" "$1" | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"; }

for v in R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY R2_ENDPOINT R2_BUCKET; do
  val="$(envget "$BACKUP_ENV_FILE" "$v")"
  [ -n "$val" ] || { echo "$v is missing in $BACKUP_ENV_FILE" >&2; exit 2; }
  printf -v "$v" '%s' "$val"
done
export AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY" AWS_DEFAULT_REGION=auto

command -v docker >/dev/null 2>&1 || { echo "docker is required" >&2; exit 2; }
command -v gpg >/dev/null 2>&1 || { echo "gpg is required" >&2; exit 2; }
command -v aws >/dev/null 2>&1 || { echo "aws CLI is required for R2" >&2; exit 2; }

mkdir -p "$LOCAL_DIR" "$GNUPGHOME"
chmod 700 "$GNUPGHOME"
gpg --batch --quiet --import "$BACKUP_PUBLIC_KEY"
gpg --batch --list-keys "$FPR" >/dev/null

STAMP="$(date -u +%Y%m%d-%H%M%SZ)"
WORK_DIR="$(mktemp -d "${LOCAL_DIR}/.work-${STAMP}-XXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT

compose_file="${N8N_COMPOSE_DIR}/docker-compose.yml"
[ -f "$compose_file" ] || { echo "missing compose file: $compose_file" >&2; exit 2; }

dc() {
  docker compose -f "$compose_file" "$@"
}

container_id="$(dc ps -q "$N8N_COMPOSE_SERVICE" | head -n1)"
[ -n "$container_id" ] || { echo "n8n container is not running (service=$N8N_COMPOSE_SERVICE)" >&2; exit 1; }

sqlite_out="$WORK_DIR/n8n-${STAMP}.sqlite"
container_sqlite="/tmp/n8n-sqlite-${STAMP}.db"
if dc exec -T "$N8N_COMPOSE_SERVICE" sh -c "command -v sqlite3 >/dev/null"; then
  dc exec -T "$N8N_COMPOSE_SERVICE" sqlite3 "${N8N_SQLITE_PATH}" ".backup '${container_sqlite}'"
  dc cp "${N8N_COMPOSE_SERVICE}:${container_sqlite}" "$sqlite_out"
  dc exec -T "$N8N_COMPOSE_SERVICE" rm -f "$container_sqlite" 2>/dev/null || true
else
  dc exec -T "$N8N_COMPOSE_SERVICE" cat "${N8N_SQLITE_PATH}" > "$sqlite_out"
fi
sqlite_size="$(stat -c %s "$sqlite_out")"
if [ "$sqlite_size" -lt "$MIN_SQLITE_BYTES" ]; then
  echo "n8n sqlite backup too small ($sqlite_size < $MIN_SQLITE_BYTES)" >&2
  exit 1
fi

export_dir="$WORK_DIR/workflows"
mkdir -p "$export_dir"
container_export="/tmp/n8n-wf-export-${STAMP}"
dc exec -T "$N8N_COMPOSE_SERVICE" rm -rf "$container_export" 2>/dev/null || true
set +e
dc exec -T "$N8N_COMPOSE_SERVICE" n8n export:workflow --all --output="$container_export" --backup
export_rc=$?
set -e
if [ "$export_rc" -ne 0 ]; then
  dc exec -T "$N8N_COMPOSE_SERVICE" n8n export:workflow --all --output="$container_export"
fi
if dc cp "${N8N_COMPOSE_SERVICE}:${container_export}/." "$export_dir/" 2>/dev/null; then
  :
elif dc cp "${N8N_COMPOSE_SERVICE}:${container_export}" "$export_dir/" 2>/dev/null; then
  :
fi
dc exec -T "$N8N_COMPOSE_SERVICE" rm -rf "$container_export" 2>/dev/null || true

wf_tar="$WORK_DIR/n8n-workflows-${STAMP}.tar.gz"
if [ -n "$(find "$export_dir" -mindepth 1 -print -quit 2>/dev/null)" ]; then
  tar -C "$export_dir" -czf "$wf_tar" .
else
  printf 'export_failed=1\n' >"$export_dir/README.txt"
  tar -C "$export_dir" -czf "$wf_tar" README.txt
fi
wf_size="$(stat -c %s "$wf_tar")"
if [ "$wf_size" -lt "$MIN_EXPORT_BYTES" ]; then
  echo "n8n workflow export too small ($wf_size < $MIN_EXPORT_BYTES)" >&2
  exit 1
fi

upload_encrypted() {
  local src="$1" base="$2"
  local enc="${LOCAL_DIR}/${base}.gpg"
  gpg --batch --yes --trust-model always -r "$FPR" -o "$enc.part" --encrypt "$src"
  mv "$enc.part" "$enc"
  local size
  size="$(stat -c %s "$enc")"
  (cd "$LOCAL_DIR" && sha256sum "${base}.gpg" > "${base}.gpg.sha256")
  for f in "${base}.gpg" "${base}.gpg.sha256"; do
    aws --endpoint-url "$R2_ENDPOINT" s3 cp "$LOCAL_DIR/$f" "s3://$R2_BUCKET/n8n/$KIND/$f" --only-show-errors
  done
  local remote
  remote="$(aws --endpoint-url "$R2_ENDPOINT" s3api head-object --bucket "$R2_BUCKET" --key "n8n/$KIND/${base}.gpg" --query ContentLength --output text)"
  [ "$remote" = "$size" ] || { echo "upload size mismatch local=$size remote=$remote for $base" >&2; exit 1; }
  echo "OK $KIND n8n artifact s3://$R2_BUCKET/n8n/$KIND/${base}.gpg encrypted_size=$size"
}

sqlite_base="vergeo5-n8n-sqlite-${STAMP}"
wf_base="vergeo5-n8n-workflows-${STAMP}"
upload_encrypted "$sqlite_out" "$sqlite_base"
upload_encrypted "$wf_tar" "$wf_base"

find "$LOCAL_DIR" -maxdepth 1 -name 'vergeo5-n8n-*' -mtime +"${KEEP_LOCAL_DAYS:-7}" -delete 2>/dev/null || true
echo "OK $KIND n8n backup complete sqlite_bytes=$sqlite_size workflow_tar_bytes=$wf_size"