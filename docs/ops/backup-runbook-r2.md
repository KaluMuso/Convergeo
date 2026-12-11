# Production database backups on Cloudflare R2 (live path)

This is the live backup design. It replaces the OCI Object Storage path described in
`backup-runbook.md` (kept for history; `infra/scripts/db-dump.sh` is still used by the nightly
CI restore drill and is untouched). Supabase's own backups are not available on the Free plan,
so this independent copy is the only production backup.

| Field | Value |
| ----- | ----- |
| Script | `infra/scripts/db-backup-r2.sh` (installed on the host as `/usr/local/bin/vergeo5-db-backup`) |
| Schedule | `infra/cron/vergeo5-backup.cron`, timezone Africa/Lusaka |
| Where | Cloudflare R2 bucket `convergeo-backups`, prefixes `db/daily/`, `db/weekly/`, `db/manual/`, `db/drill/` |
| Format | `pg_dump -Fc`, streamed into GPG, so no plaintext dump touches disk |
| RPO / RTO | at most 12 hours of data (twice daily) / 30 minutes (target, proven by the monthly drill) |

> **Second, independent copy (OCI VM to Backblaze B2, read-only database role, automatic weekly test restore):**
> see `backup-b2-setup.md`.

## Schedule

| Job | When (Lusaka) | Prefix |
| --- | --- | --- |
| Daily backup | 02:00 and 14:00 | `db/daily/` |
| Weekly copy | Sunday 03:30 | `db/weekly/` |
| Weekly checksum check (no decryption) | Sunday, by the operator or a staging job: download the newest daily object, run `sha256sum -c`, confirm the recipient with `gpg --list-packets` | none |
| Monthly timed restore onto staging | first Saturday, supervised, with the offline key | log entry in `docs/ops/drill-log.md` |
| Freshness watchdog (n8n, email) | hourly; alerts when the newest `db/daily/` object is 14 hours old or more | n/a |
| n8n state backup | 03:15 daily (Africa/Lusaka) | `n8n/daily/` |

## n8n automation database (#1154)

n8n keeps workflow definitions, credentials (encrypted with `N8N_ENCRYPTION_KEY`), and execution
history in `/home/node/.n8n/database.sqlite`. That state is independent of the Supabase logical
backups above and must be backed up separately.

| Field | Value |
| ----- | ----- |
| Script | `infra/scripts/n8n-backup-r2.sh` (install on host as `/usr/local/bin/vergeo5-n8n-backup`) |
| Schedule | `infra/cron/vergeo5-backup.cron` — daily 03:15 Africa/Lusaka |
| Artifacts | Encrypted sqlite dump + encrypted workflow JSON export (tar.gz) |
| R2 prefix | `n8n/daily/` (manual copies under `n8n/manual/`) |
| Encryption | Same founder GPG public key + `/root/vergeo5-backup.env` R2 credentials as `db-backup-r2.sh` |

Operator install (host, not CI):

```bash
sudo install -m 0750 infra/scripts/n8n-backup-r2.sh /usr/local/bin/vergeo5-n8n-backup
sudo install -m 0644 infra/cron/vergeo5-backup.cron /etc/cron.d/vergeo5-backup
# Reuse existing BACKUP_GPG_FPR, BACKUP_ENV_FILE, BACKUP_PUBLIC_KEY from the DB backup install.
sudo /usr/local/bin/vergeo5-n8n-backup manual
```

Restore is founder-operated: decrypt the sqlite backup, stop n8n, replace
`/home/node/.n8n/database.sqlite`, restart, then optionally import workflow JSON via
`n8n import:workflow`. Never restore n8n sqlite onto production while workflows are active
without a maintenance window.

## Retention and expiry (approved by the founder, every rule is at least 30 days)

The bucket lock keeps every object for 30 days, so lifecycle rules must never expire sooner.

| Prefix | Expire after | Why |
| --- | --- | --- |
| `db/daily/` | 35 days | five days beyond the 30-day lock |
| `db/weekly/` | 120 days | about 17 weekly copies for slow-discovered damage |
| `db/manual/` | 60 days | ad-hoc dumps before risky changes |
| `db/drill/` | 90 days | drill history |
| `n8n/daily/` | 35 days | same cushion as `db/daily/` |
| `n8n/manual/` | 60 days | ad-hoc n8n exports before risky workflow edits |

Cost: each encrypted dump is about 1.3 MB today. Roughly 70 daily plus 17 weekly plus a few manual
copies is under 300 MB, inside the R2 free tier (10 GB). Expected cost is $0 per month; recheck if the
database passes 1 GB.

## Keys and custody (decided 28 Nov)

- Backups are encrypted to a public GPG key. The private key is held offline by the founder.
- The server holds only the public key, so a stolen bucket or R2 token cannot read a backup.
- **No decryption key lives on the production server.** Any interim passphrase file used for the first
  one-off dump must be deleted once that dump is re-encrypted to the public key.
- The R2 token on the server is scoped to this one bucket (Object Read and Write; R2 has no write-only token).
- Until a staging box exists the drill is: weekly checksum check, plus a manual restore each month using the
  offline key. When the staging box exists, the drill key lives there and `infra/scripts/db-restore-drill-r2.sh`
  runs there, not on the production host.

## Restore (real incident)

Follow `runbook-disaster-recovery.md` section 1 (freeze money first). In place of step B2:

```bash
# Download the newest object (names only here; keys come from /root/vergeo5-backup.env).
aws --endpoint-url "$R2_ENDPOINT" s3 cp "s3://$R2_BUCKET/db/daily/<object>.dump.gpg" .
sha256sum -c <object>.dump.gpg.sha256
gpg --decrypt -o restore.dump <object>.dump.gpg      # needs the offline private key
pg_restore --no-owner --no-privileges -d "$TARGET_DB_URL" restore.dump
psql -v ON_ERROR_STOP=1 "$TARGET_DB_URL" -f scripts/ops/restore-smoke.sql
```

Dumps do not contain Storage files (KYC documents, order evidence) or custom-role passwords.
Storage files need a separate copy; see the follow-up list below.

## Drill evidence

Append every drill to `docs/ops/drill-log.md` (date, source object name, target, timings, PASS/FAIL).
Launch gate G7 passes only after one timed restore of a real R2 object is logged there.

## Follow-ups not done in this change

- Weekly copy of the Supabase Storage buckets (about 240 kB today).
- A second watchdog check on `db/drill/` that alerts if no passing drill marker exists for 9 days (only once drills write markers).
- A small script for the weekly checksum check, so the operator does not run it by hand.
- Remove the OCI path (`db-dump.sh`, `infra/n8n/backup.json`, validators and tests) once nothing depends on it.
- n8n R2 freshness watchdog (mirror `db/daily/` 14h alert for `n8n/daily/`).
