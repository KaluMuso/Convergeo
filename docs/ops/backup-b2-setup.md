# Independent nightly backup to Backblaze B2, with an automatic test restore

Added 11 Dec 2026. Nothing in this document is switched on by merging it: every step below is done by the
founder (account, keys, cron install). Plan and reasoning: the 11 Dec backup-state plan in the project files.

**What "independent" means here.** The Hetzner R2 backup (`backup-runbook-r2.md`) stays as it is. This second
backup differs in every part that can fail:

| | Hetzner R2 backup | Independent B2 backup |
|---|---|---|
| Machine | Hetzner API host | OCI VM |
| Database login | service-role connection string | `backup_reader` (read-only role, migration `20261212040000`) |
| Storage | Cloudflare R2 | Backblaze B2 (different company) |
| Who can decrypt | King's offline key | King's offline key **and** the restore-test key (secret half only on the OCI VM) |
| Script | `infra/scripts/db-backup-r2.sh` | `infra/scripts/db-backup-b2.sh` |

Pieces: `db-backup-b2.sh` (nightly 03:45 Lusaka) · `db-restore-test-b2.sh` (Sunday 05:30, throwaway container) ·
`infra/n8n/backup-freshness-b2.json` (daily 06:00 check, ships inactive) · `infra/cron/oci-backup.cron`.

**What it does not protect against.** The VM holds the write key, the read key, the restore-test secret key and the
reader login, so a compromised VM can read and decrypt data (the reader login already gives full read). The write key
cannot delete or overwrite-delete existing backups, and the Hetzner/R2 copy is separate, but this is not
"ransomware-proof". The `vault` schema (Supabase secrets) is excluded from the dump on purpose.

Retention is set in the bucket, not in the scripts: 14 dailies, 8 weeklies, 6 monthlies.
Cost: about 1.5 MB per dump, far inside the B2 free 10 GB.

**Never paste a key, password or database URL into chat, a ticket or a PR.** Type them straight into the root-only
env files on the VM.

## 1. Check the OCI VM (read-only)

Run on the VM (the prod host cannot reach it, so this is a founder step) and send back the output:

```bash
ssh <oci-user>@<oci-ip> 'cat /etc/os-release | head -3; uname -m; df -h /; docker -v; gpg --version | head -1; pg_dump --version; aws --version; jq --version; curl -sI https://s3.us-west-004.backblazeb2.com | head -1'
```

Needed: Docker, `gpg`, `jq`, AWS CLI v2 and **`pg_dump` 17 or newer** (Supabase runs Postgres 17.6; an older `pg_dump`
refuses). Missing pieces on Ubuntu: `sudo apt install -y gnupg jq docker.io`, PostgreSQL client 17 from the PGDG apt
repo (`postgresql-client-17`), AWS CLI v2 from the official installer (pick the aarch64 build on an Ampere VM).

## 2. Backblaze B2: account, bucket, three keys, lifecycle (founder, about 15 minutes)

1. Create a Backblaze account (free tier, 10 GB). Turn on two-step verification. Do not reuse the Cloudflare login.
2. **Buckets, Create a Bucket.** Name: `convergeo-db-backups-<4 random letters>` (names are global). Files in Bucket
   are **Private**. Default encryption: Enable (SSE-B2). Object Lock: leave **off**. Note the bucket's **S3 endpoint**
   on the bucket page (looks like `https://s3.us-west-004.backblazeb2.com`); the scripts read the region from it.
3. **Lifecycle Settings, Use custom lifecycle rules.** Add one rule per prefix (B2 hides a file after N days, then
   deletes it after the second number):

   | File name prefix | Days from uploading to hiding | Days from hiding to deleting |
   |---|---|---|
   | `db/daily/` | 14 | 1 |
   | `db/weekly/` | 56 | 1 |
   | `db/monthly/` | 186 | 1 |
   | `db/manual/` | 60 | 1 |
   | `heartbeat/` | 30 | 1 |

4. **Application Keys.** The website only offers broad presets, so create three least-privilege keys with the B2
   command-line tool (install `b2` from Backblaze; `b2 account authorize` with your master key once, then delete the
   master key from your shell history). Each command prints the key id and key **once**: put them straight into the
   env files in section 4.

   ```bash
   B=convergeo-db-backups-xxxx          # your bucket name
   b2 key create --bucket $B backup-writer   listFiles,writeFiles
   b2 key create --bucket $B restore-reader  listFiles,readFiles
   b2 key create --bucket $B --name-prefix heartbeat/ heartbeat-reader listFiles,readFiles
   ```

   - `backup-writer` can add files and list them. It cannot read, overwrite-delete or change anything.
   - `restore-reader` is used only by the weekly test restore.
   - `heartbeat-reader` can only read the two small status files, for n8n.
5. First night check (section 6) confirms the writer key works with the S3 calls the script uses
   (`s3 cp` and `list-objects-v2`). If B2 answers AccessDenied, tell me the call and I adjust the script.

## 3. Database login (founder, after the migration is pushed to prod)

Migration `20261212040000_backup_reader_role.sql` creates the role without a password. It goes through the normal
staging-then-prod push. After the prod push, in the Supabase SQL editor (run once, the password is not in any file):

```sql
alter role backup_reader password '<generate 32+ random characters, letters and digits only>';
```

Connection string for the VM: Supabase Dashboard, Connect, **Session pooler** (port 5432, IPv4). Replace the user with
`backup_reader.<project-ref>` and the password with the one above.

## 4. Install on the OCI VM (founder)

```bash
sudo -i
# a) restore-test key: secret half stays on this VM, no passphrase, used only by the weekly test
export GNUPGHOME=/root/.gnupg-vergeo5-restore-test; mkdir -p -m 700 $GNUPGHOME
gpg --batch --passphrase '' --quick-generate-key "Vergeo5 restore-test (OCI VM)" default default 0
RFPR=$(gpg --with-colons --list-keys | awk -F: '/^fpr/{print $10; exit}'); echo "$RFPR"     # public information
gpg --armor --export "$RFPR" > /root/vergeo5-restore-test-public.asc
# b) King's public key: copy backup/vergeo5-backup-public.asc from the project files to /root/vergeo5-backup-public.asc
# c) code
git clone https://github.com/KaluMuso/Convergeo /root/vergeo5       # or copy infra/scripts and scripts/ops + scripts/db
install -m 0750 /root/vergeo5/infra/scripts/db-backup-b2.sh /usr/local/bin/vergeo5-db-backup-b2
install -m 0750 /root/vergeo5/infra/scripts/db-restore-test-b2.sh /usr/local/bin/vergeo5-db-restore-test-b2
# d) env files, root only (edit with nano; values never in chat)
umask 077
cat > /root/vergeo5-backup-b2.env <<'EOF'
B2_KEY_ID=<backup-writer key id>
B2_APP_KEY=<backup-writer key>
B2_ENDPOINT=https://s3.us-west-004.backblazeb2.com
B2_BUCKET=<bucket name>
EOF
cat > /root/vergeo5-restore-test-b2.env <<'EOF'
B2_KEY_ID=<restore-reader key id>
B2_APP_KEY=<restore-reader key>
B2_ENDPOINT=https://s3.us-west-004.backblazeb2.com
B2_BUCKET=<bucket name>
EOF
cat > /root/vergeo5-backup-reader.env <<'EOF'
BACKUP_READER_URL=<session pooler string from section 3>
EOF
```

Cron is **not** installed yet. Fill `BACKUP_RESTORE_FPR` (the `$RFPR` value) into `/etc/cron.d/vergeo5-backup-b2`
from `infra/cron/oci-backup.cron` only after the manual run in section 5 succeeds.

## 5. First run by hand, then the first test restore

```bash
export BACKUP_GPG_FPR=AC432001B8B30ADA432C882DFC701AE198392EAD BACKUP_RESTORE_FPR=<the $RFPR value>
/usr/local/bin/vergeo5-db-backup-b2 manual          # prints "OK manual ..."; check size is about 1.5 MB
/usr/local/bin/vergeo5-db-backup-b2                 # the nightly path, writes heartbeat/latest.json
BACKUP_B2_ENV_FILE=/root/vergeo5-backup-b2.env /usr/local/bin/vergeo5-db-restore-test-b2   # prints "RESTORE TEST pass"
```

A failed test prints the reason (for example `row count orders: restored 3, expected about 40`) and writes it to
`/var/tmp/vergeo5-restore-test-result.json`. Then install the cron file with `BACKUP_RESTORE_FPR` filled in.

## 6. n8n freshness check (inactive until King says go)

Import `infra/n8n/backup-freshness-b2.json`, create an **HTTP Basic Auth** credential with the `heartbeat-reader` key id
as user and key as password, attach it to "Authorize B2", set `BACKUP_B2_BUCKET` in the n8n environment
(`OPS_ALERT_EMAIL_TO` already exists), run it once manually with a dry run, then activate. It emails when the newest
backup is older than 26 hours, tiny, or unreadable, when the last test restore failed, or when no passing test restore
exists for 8 days.

## 7. One-off restore test on your PC this weekend (proves the file and your key)

Needs Docker Desktop and Gpg4win. Use the newest `db/daily/` object in R2 (bucket `convergeo-backups`), downloading the
`.dump.gpg` and its `.sha256` file. In PowerShell, in the download folder:

```powershell
$f = "vergeo5-prod-<stamp>.dump.gpg"
(Get-FileHash $f -Algorithm SHA256).Hash.ToLower()          # must equal the first word inside the .sha256 file
gpg --decrypt --output prod.dump $f                         # asks for your passphrase
docker run -d --name restore-test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=restore pgvector/pgvector:pg17
docker cp prod.dump restore-test:/tmp/prod.dump
docker exec restore-test pg_restore -U postgres -d restore --no-owner --no-privileges /tmp/prod.dump
```

Errors that mention missing roles or Supabase-only extensions (`supabase_vault`, `pg_graphql`, `pg_net`) are expected.
Errors about `public` tables are not: copy the first few to me.

Then run this count query on the **restored copy** and, as close in time as possible, on **prod** (Supabase SQL editor):

```sql
select 'orders' as t, count(*) from public.orders union all
select 'order_items', count(*) from public.order_items union all
select 'payments', count(*) from public.payments union all
select 'payouts', count(*) from public.payouts union all
select 'ledger_transactions', count(*) from public.ledger_transactions union all
select 'ledger_postings', count(*) from public.ledger_postings union all
select 'vendors', count(*) from public.vendors union all
select 'vendor_listings', count(*) from public.vendor_listings union all
select 'profiles', count(*) from public.profiles union all
select 'migrations', count(*) from supabase_migrations.schema_migrations;
-- must be 0 on the restored copy (money balances):
select coalesce(sum(amount_ngwee), 0) as ledger_sum from public.ledger_postings;
-- must return no rows on the restored copy (every public table has RLS on):
select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public' and c.relkind in ('r','p') and not c.relrowsecurity;
-- newest order time, compare to prod:
select max(created_at) from public.orders;
```

Pass means: counts equal or only slightly lower than prod (anything that happened after the dump is missing), ledger sum
is 0, the RLS query returns nothing. If you have the repo, the stricter checks are
`Get-Content scripts\ops\restore-smoke.sql | docker exec -i restore-test psql -U postgres -d restore -v ON_ERROR_STOP=1`
and the same for `scripts\ops\recovery-rls-check.sql` and `scripts\db\ledger-invariants.sql`.
Clean up with `docker rm -f restore-test` and delete `prod.dump` (it is plaintext).
Log the result in `docs/ops/drill-log.md`.

## 8. If something fails

| Symptom | Meaning |
|---|---|
| `pg_dump: error: aborting because of server version mismatch` | VM `pg_dump` older than 17: install `postgresql-client-17`. |
| `permission denied` during dump | `backup_reader` grants missing: migration not pushed, or the role was created without INHERIT (re-run the migration). |
| `query would be affected by row-level security policy` | role lacks BYPASSRLS: re-run the migration. |
| `AccessDenied` from B2 | wrong key type, or the bucket or prefix in the key does not match. |
| Test restore `RLS off on: <table>` | a new table shipped without RLS: that is a real security finding. |
