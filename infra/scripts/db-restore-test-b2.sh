#!/usr/bin/env bash
# Automated test restore of the independent B2 backup. Runs weekly on the OCI VM (and once by hand
# before the pilot). Touches no production or staging database: everything happens in a throwaway
# Postgres container that is removed at the end.
#
# 1. Read heartbeat/latest.json, download the newest dump named there, check its sha256.
# 2. Decrypt with the restore-test key (secret half lives only on this VM).
# 3. pg_restore into a throwaway pgvector container.
# 4. Assert (any failure = FAIL, result is written to heartbeat/restore-test.json either way):
#    - restore smoke (scripts/ops/restore-smoke.sql) and RLS check (scripts/ops/recovery-rls-check.sql)
#    - ledger invariants (scripts/db/ledger-invariants.sql: every transaction and the system sum to zero)
#    - core table row counts within TOLERANCE_PCT (default 2) of the heartbeat counts
#    - newest orders.created_at in the restore is at least as new as the heartbeat says (age is reported, not failed:
#      a quiet day can have no new order)
#    - RLS is enabled on every ordinary table in schema public
#
# Inputs (names only): BACKUP_B2_READ_ENV_FILE (B2_KEY_ID, B2_APP_KEY = read key, B2_ENDPOINT, B2_BUCKET;
# default /root/vergeo5-restore-test-b2.env), RESTORE_GNUPGHOME (keyring with the restore-test secret
# key), REPO_DIR (checkout holding the SQL files above), DRILL_PG_IMAGE (default pgvector/pgvector:pg17;
# must match the Supabase major version).
#
# Exit codes: 0 pass, 1 fail, 2 configuration error.
set -euo pipefail
umask 077

ENV_FILE="${BACKUP_B2_READ_ENV_FILE:-/root/vergeo5-restore-test-b2.env}"
RESTORE_GNUPGHOME="${RESTORE_GNUPGHOME:-/root/.gnupg-vergeo5-restore-test}"
REPO_DIR="${REPO_DIR:-/root/vergeo5}"
PG_IMAGE="${DRILL_PG_IMAGE:-pgvector/pgvector:pg17}"
TOLERANCE_PCT="${TOLERANCE_PCT:-2}"

envget() { { grep -m1 -E "^$2=" "$1" || true; } | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'\$//"; }
for v in B2_KEY_ID B2_APP_KEY B2_ENDPOINT B2_BUCKET; do
  val="$(envget "$ENV_FILE" "$v")"
  [ -n "$val" ] || { echo "$v is missing in $ENV_FILE" >&2; exit 2; }
  printf -v "$v" '%s' "$val"
done
export AWS_ACCESS_KEY_ID="$B2_KEY_ID" AWS_SECRET_ACCESS_KEY="$B2_APP_KEY" AWS_DEFAULT_REGION="${B2_REGION:-us-west-004}"
export AWS_REQUEST_CHECKSUM_CALCULATION=when_required AWS_RESPONSE_CHECKSUM_VALIDATION=when_required
s3() { aws --endpoint-url "$B2_ENDPOINT" "$@"; }
for f in scripts/ops/restore-smoke.sql scripts/ops/recovery-rls-check.sql scripts/db/ledger-invariants.sql; do
  [ -f "$REPO_DIR/$f" ] || { echo "missing $REPO_DIR/$f" >&2; exit 2; }
done

WORK="$(mktemp -d /var/tmp/vergeo5-restore-test.XXXXXX)"
CNAME="vergeo5-restore-test-$$"
STATUS="fail"; DETAIL="unknown"; DUMP="unknown"
START="$(date -u +%s)"
cleanup() {
  docker rm -f "$CNAME" > /dev/null 2>&1 || true
  local secs=$(( $(date -u +%s) - START ))
  printf '{"status":"%s","detail":"%s","dump":"%s","seconds":%s,"finished_utc":"%s"}\n' \
    "$STATUS" "$DETAIL" "$DUMP" "$secs" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$WORK/result.json"
  # The read key may not be allowed to write; the nightly key writes the marker if a separate
  # BACKUP_B2_ENV_FILE is supplied. Failure to upload never hides the local result.
  local out="${RESULT_FILE:-/var/tmp/vergeo5-restore-test-result.json}"
  cp "$WORK/result.json" "$out"
  if [ -n "${BACKUP_B2_ENV_FILE:-}" ] && [ -f "$BACKUP_B2_ENV_FILE" ]; then
    (
      AWS_ACCESS_KEY_ID="$(envget "$BACKUP_B2_ENV_FILE" B2_KEY_ID)"
      AWS_SECRET_ACCESS_KEY="$(envget "$BACKUP_B2_ENV_FILE" B2_APP_KEY)"
      export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY
      s3 s3 cp "$WORK/result.json" "s3://$B2_BUCKET/heartbeat/restore-test.json" --only-show-errors
    ) || echo "WARN: could not upload restore-test marker" >&2
  fi
  rm -rf "$WORK"
  echo "RESTORE TEST $STATUS ($DETAIL) in ${secs}s"
}
trap cleanup EXIT
fail() { DETAIL="$1"; exit 1; }

s3 s3 cp "s3://$B2_BUCKET/heartbeat/latest.json" "$WORK/latest.json" --only-show-errors || fail "no heartbeat"
DUMP="$(jq -r .name "$WORK/latest.json")"
[[ "$DUMP" =~ ^vergeo5-prod-[0-9]{8}-[0-9]{6}Z\.dump\.gpg$ ]] || fail "bad dump name in heartbeat"
s3 s3 cp "s3://$B2_BUCKET/db/daily/$DUMP" "$WORK/in.gpg" --only-show-errors || fail "dump download failed"
s3 s3 cp "s3://$B2_BUCKET/db/daily/$DUMP.sha256" "$WORK/in.sha256" --only-show-errors || fail "checksum download failed"
[ "$(sha256sum "$WORK/in.gpg" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$WORK/in.sha256")" ] || fail "checksum mismatch"
[ "$(sha256sum "$WORK/in.gpg" | cut -d' ' -f1)" = "$(jq -r .sha256 "$WORK/latest.json")" ] || fail "checksum differs from heartbeat"

GNUPGHOME="$RESTORE_GNUPGHOME" gpg --batch --quiet --decrypt -o "$WORK/in.dump" "$WORK/in.gpg" || fail "decrypt failed"
rm -f "$WORK/in.gpg"

docker run -d --name "$CNAME" -e POSTGRES_PASSWORD=drill -e POSTGRES_DB=drill "$PG_IMAGE" > /dev/null
for _ in $(seq 1 60); do docker exec "$CNAME" pg_isready -U postgres -d drill > /dev/null 2>&1 && break; sleep 1; done
docker exec "$CNAME" pg_isready -U postgres -d drill > /dev/null || fail "throwaway postgres did not start"
docker cp "$WORK/in.dump" "$CNAME:/tmp/in.dump"
# Errors for Supabase-only roles/extensions are expected; the assertions below decide pass or fail.
docker exec "$CNAME" pg_restore -U postgres -d drill --no-owner --no-privileges /tmp/in.dump > "$WORK/restore.log" 2>&1 || true
ERRS="$(grep -c 'error:' "$WORK/restore.log" || true)"
psqlc() { docker exec -i "$CNAME" psql -U postgres -d drill -v ON_ERROR_STOP=1 "$@"; }

psqlc < "$REPO_DIR/scripts/ops/restore-smoke.sql" > "$WORK/smoke.log" 2>&1 || fail "smoke failed ($ERRS restore errors)"
psqlc < "$REPO_DIR/scripts/ops/recovery-rls-check.sql" > "$WORK/rls.log" 2>&1 || fail "critical-table RLS check failed"
psqlc < "$REPO_DIR/scripts/db/ledger-invariants.sql" > "$WORK/ledger.log" 2>&1 || fail "ledger invariants failed"

NORLS="$(psqlc -tA -c "select string_agg(c.relname, ',') from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in ('r','p') and not c.relrowsecurity")"
[ -z "$NORLS" ] || fail "RLS off on: $(echo "$NORLS" | cut -c1-120)"

for t in $(jq -r '.counts | keys[]' "$WORK/latest.json"); do
  want="$(jq -r ".counts.\"$t\"" "$WORK/latest.json")"
  got="$(psqlc -tA -c "select count(*) from public.\"$t\"")"
  # Allow TOLERANCE_PCT either way (writes during the dump, plus a floor of 2 rows for tiny tables).
  ok="$(awk -v w="$want" -v g="$got" -v p="$TOLERANCE_PCT" 'BEGIN{d=(g>w)?g-w:w-g; t=w*p/100; if(t<2)t=2; print (d<=t)?"yes":"no"}')"
  [ "$ok" = "yes" ] || fail "row count $t: restored $got, expected about $want"
done

NEWEST="$(jq -r .newest_order_utc "$WORK/latest.json")"
if [ -n "$NEWEST" ]; then
  GOT_NEWEST="$(psqlc -tA -c "select to_char(max(created_at) at time zone 'utc','YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"') from public.orders")"
  [ "$GOT_NEWEST" = "$NEWEST" ] || [ "$(date -u -d "$GOT_NEWEST" +%s)" -ge "$(date -u -d "$NEWEST" +%s)" ] || fail "newest order in restore is older than the heartbeat says"
  AGE_H=$(( ( $(date -u +%s) - $(date -u -d "$GOT_NEWEST" +%s) ) / 3600 ))
  # Quiet pilot days can legitimately have no order for a day: this is a warning-grade signal kept in the detail.
  ORDER_NOTE="newest order ${AGE_H}h old"
else
  ORDER_NOTE="no orders yet"
fi
STATUS="pass"; DETAIL="restore ok, smoke+rls+ledger ok, counts within ${TOLERANCE_PCT}%, ${ORDER_NOTE}, restore errors tolerated: $ERRS"
