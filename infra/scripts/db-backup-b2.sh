#!/usr/bin/env bash
# Independent nightly production database backup -> Backblaze B2 (second company, second credential).
#
# Runs on the OCI VM, NOT on the Hetzner API host. It is deliberately separate from
# infra/scripts/db-backup-r2.sh: different machine, different database login (the read-only
# backup_reader role, never the service-role URL), different storage account, and two GPG
# recipients (King's offline key + the restore-test key whose secret half lives only on this VM).
#
# Streams pg_dump -Fc into gpg (no plaintext dump on disk), uploads the encrypted file and a sha256
# file, then writes heartbeat/latest.json (size, sha256, per-table row counts) for the restore test
# and the n8n freshness check. Weekly (Sunday) and monthly (1st) copies are uploaded under their own
# prefixes; B2 lifecycle rules (set in the bucket, see docs/ops/backup-b2-setup.md) do the pruning.
#
# Usage: db-backup-b2.sh            (nightly; adds weekly/monthly copies on Sunday / the 1st)
#        db-backup-b2.sh manual     (extra dump under db/manual/ before a risky change)
#
# Inputs (names only; values live in root-only env files on the VM, never in the repo):
#   BACKUP_B2_ENV_FILE    B2_KEY_ID, B2_APP_KEY (write-only key), B2_ENDPOINT, B2_BUCKET
#                         (default /root/vergeo5-backup-b2.env)
#   BACKUP_READER_ENV_FILE  BACKUP_READER_URL = postgres URL for the read-only role
#                         (default /root/vergeo5-backup-reader.env)
#   BACKUP_PUBLIC_KEY     King's public GPG key file (default /root/vergeo5-backup-public.asc)
#   BACKUP_GPG_FPR        King's key fingerprint (public information)
#   BACKUP_RESTORE_FPR    restore-test key fingerprint (public information)
#   BACKUP_RESTORE_PUBLIC_KEY  public half of the restore-test key
#
# Exit codes: 0 ok, 1 failure, 2 usage / configuration error.
set -euo pipefail
umask 077

KIND="${1:-nightly}"
case "$KIND" in nightly | manual) ;; *) echo "usage: $0 [nightly|manual]" >&2; exit 2 ;; esac

BACKUP_B2_ENV_FILE="${BACKUP_B2_ENV_FILE:-/root/vergeo5-backup-b2.env}"
BACKUP_READER_ENV_FILE="${BACKUP_READER_ENV_FILE:-/root/vergeo5-backup-reader.env}"
BACKUP_PUBLIC_KEY="${BACKUP_PUBLIC_KEY:-/root/vergeo5-backup-public.asc}"
BACKUP_RESTORE_PUBLIC_KEY="${BACKUP_RESTORE_PUBLIC_KEY:-/root/vergeo5-restore-test-public.asc}"
FPR="${BACKUP_GPG_FPR:-}"
RFPR="${BACKUP_RESTORE_FPR:-}"
[ -n "$FPR" ] || { echo "BACKUP_GPG_FPR must be set (King public key fingerprint)" >&2; exit 2; }
[ -n "$RFPR" ] || { echo "BACKUP_RESTORE_FPR must be set (restore-test key fingerprint)" >&2; exit 2; }
# Exactly 40 hex characters: a key id, e-mail address or typo must never select a different key.
for f in "$FPR" "$RFPR"; do
  [[ "$f" =~ ^[0-9A-Fa-f]{40}$ ]] || { echo "GPG fingerprint must be 40 hex characters" >&2; exit 2; }
done
LOCAL_DIR="${BACKUP_LOCAL_DIR:-/var/backups/vergeo5-b2}"
KEEP_LOCAL_DAYS="${KEEP_LOCAL_DAYS:-3}"
MIN_BYTES="${BACKUP_MIN_BYTES:-51200}"
GNUPGHOME="${BACKUP_GNUPGHOME:-/root/.gnupg-vergeo5-backup-b2}"
export GNUPGHOME

# Tables whose row counts go into the heartbeat (the restore test compares against them).
COUNT_TABLES=(orders payments ledger_postings ledger_transactions vendors payouts vendor_listings profiles)

envget() { { grep -m1 -E "^$2=" "$1" || true; } | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"; }

PGURL="$(envget "$BACKUP_READER_ENV_FILE" BACKUP_READER_URL)"
[ -n "$PGURL" ] || { echo "BACKUP_READER_URL is not set in $BACKUP_READER_ENV_FILE" >&2; exit 2; }
for v in B2_KEY_ID B2_APP_KEY B2_ENDPOINT B2_BUCKET; do
  val="$(envget "$BACKUP_B2_ENV_FILE" "$v")"
  [ -n "$val" ] || { echo "$v is missing in $BACKUP_B2_ENV_FILE" >&2; exit 2; }
  printf -v "$v" '%s' "$val"
done
# SigV4 needs the region from the endpoint host (s3.<region>.backblazeb2.com) unless B2_REGION is set.
B2_REGION="${B2_REGION:-$(sed -E -n 's#^https?://s3\.([a-z0-9-]+)\.backblazeb2\.com.*#\1#p' <<< "$B2_ENDPOINT")}"
[ -n "$B2_REGION" ] || { echo "cannot derive B2 region from B2_ENDPOINT; set B2_REGION" >&2; exit 2; }
export AWS_ACCESS_KEY_ID="$B2_KEY_ID" AWS_SECRET_ACCESS_KEY="$B2_APP_KEY" AWS_DEFAULT_REGION="$B2_REGION"
# B2's S3 API rejects the SDK's default trailing checksums on some versions; keep requests plain.
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
s3() { aws --endpoint-url "$B2_ENDPOINT" "$@"; }

mkdir -p "$LOCAL_DIR" "$GNUPGHOME"
chmod 700 "$GNUPGHOME"
gpg --batch --quiet --import "$BACKUP_PUBLIC_KEY" "$BACKUP_RESTORE_PUBLIC_KEY"
gpg --batch --list-keys "$FPR" > /dev/null
gpg --batch --list-keys "$RFPR" > /dev/null

STAMP="$(date -u +%Y%m%d-%H%M%SZ)"
NAME="vergeo5-prod-$STAMP.dump"
OUT="$LOCAL_DIR/$NAME.gpg"
trap 'rm -f "$OUT.part"' EXIT

# Row counts first (read-only), so the restore test can allow for writes that land during the dump.
COUNTS="{"
for t in "${COUNT_TABLES[@]}"; do
  n="$(psql "$PGURL" -v ON_ERROR_STOP=1 -tA -c "select count(*) from public.\"$t\"")"
  [[ "$n" =~ ^[0-9]+$ ]] || { echo "could not count $t" >&2; exit 1; }
  COUNTS+="\"$t\":$n,"
done
COUNTS="${COUNTS%,}}"
NEWEST_ORDER="$(psql "$PGURL" -v ON_ERROR_STOP=1 -tA -c "select coalesce(to_char(max(created_at) at time zone 'utc','YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'),'') from public.orders")"

# pipefail makes a failed pg_dump fail the whole job (no half-written file is promoted).
# The vault schema (Supabase secrets) is deliberately not copied.
pg_dump "$PGURL" -Fc --no-owner --no-privileges --exclude-schema=vault |
  gpg --batch --yes --trust-model always -r "$FPR" -r "$RFPR" -o "$OUT.part" --encrypt
mv "$OUT.part" "$OUT"

SIZE="$(stat -c %s "$OUT")"
if [ "$SIZE" -lt "$MIN_BYTES" ]; then
  echo "encrypted dump too small ($SIZE bytes < $MIN_BYTES)" >&2
  rm -f "$OUT"
  exit 1
fi
(cd "$LOCAL_DIR" && sha256sum "$NAME.gpg" > "$NAME.gpg.sha256")
SHA="$(cut -d' ' -f1 "$LOCAL_DIR/$NAME.gpg.sha256")"

upload() { # prefix
  local prefix="$1" f
  for f in "$NAME.gpg" "$NAME.gpg.sha256"; do
    s3 s3 cp "$LOCAL_DIR/$f" "s3://$B2_BUCKET/$prefix/$f" --only-show-errors
  done
  # The key has no read right, so verify by listing: the object must exist with the same size.
  local remote
  remote="$(s3 s3api list-objects-v2 --bucket "$B2_BUCKET" --prefix "$prefix/$NAME.gpg" \
    --query 'Contents[0].Size' --output text)"
  [ "$remote" = "$SIZE" ] || { echo "upload size mismatch prefix=$prefix local=$SIZE remote=$remote" >&2; exit 1; }
}

if [ "$KIND" = "manual" ]; then
  upload db/manual
else
  upload db/daily
  [ "$(date -u +%u)" = "7" ] && upload db/weekly
  [ "$(date -u +%d)" = "01" ] && upload db/monthly
fi

HB="$LOCAL_DIR/latest.json"
printf '{"name":"%s","kind":"%s","finished_utc":"%s","bytes":%s,"sha256":"%s","recipients":["%s","%s"],"newest_order_utc":"%s","counts":%s}\n' \
  "$NAME.gpg" "$KIND" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$SIZE" "$SHA" "$FPR" "$RFPR" "$NEWEST_ORDER" "$COUNTS" > "$HB"
# Manual dumps do not move the nightly heartbeat (the freshness check watches the nightly job).
[ "$KIND" = "manual" ] || s3 s3 cp "$HB" "s3://$B2_BUCKET/heartbeat/latest.json" --only-show-errors

find "$LOCAL_DIR" -name 'vergeo5-prod-*' -mtime +"$KEEP_LOCAL_DAYS" -delete
echo "OK $KIND s3://$B2_BUCKET/db/ $NAME.gpg encrypted_size=$SIZE"
