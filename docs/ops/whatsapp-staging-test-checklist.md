# Staging WhatsApp test checklist (Batch N)

Manual operator runbook for proving Meta Cloud API outbound + inbound on the **staging plane only**. No production credentials in git, Slack, or agent logs — King sets values on the staging host (the Hetzner box).

**Scope:** docs + `scripts/ops/staging_whatsapp_outbox.py` (read-only). Does not merge app logic, migrations, or secrets.

**Checked against master on 23 Dec 2026** (send switch and allowlist in `whatsapp_guard.py`, staging allowlist, inbound table from `20261222170000_whatsapp_inbound_messages.sql`). The script prints masked phone numbers and only the last 6 characters of a WhatsApp message id, because the full id encodes the recipient's number. Never paste a full message id or a phone number into a ticket or PR.

**References:** [WhatsApp activation](./whatsapp-cloud-api-setup.md) · [Templates](./whatsapp-templates.md) · Staging outbound allowlist ([#1547](https://github.com/KaluMuso/Convergeo/pull/1547)) · Staging API redeploy (`infra/staging/redeploy-api-staging.sh`) · Forbidden prod refs (`infra/staging/forbidden-production-identifiers.env`).

---

## 0. Preconditions

| Check                                                                                                           | Pass |
| --------------------------------------------------------------------------------------------------------------- | ---- |
| Staging Supabase project ref is `iyasmrmbcrvlfxpzescb` (≠ `dpadrlxukcjbewpqympu`)                               |      |
| Staging API hostname is `api.staging.vergeo5.com` (≠ `api.vergeo5.com`)                                         |      |
| Meta templates needed for the order walkthrough are approved (at minimum `order_confirmed`, `vendor_new_order`) |      |
| King's personal test handset is on Meta's allowed recipient list for the WABA test number                       |      |

King's own test handset is the only recipient for outbound allowlist tests. Its number is kept out of this repo: write it as `+260XXXXXXXXX` in the env file (the allowlist also accepts the local `09…`/`07…` form and normalizes it).

Business WhatsApp number used for inbound callback tests (message _to_ the platform): **+260 951 537 030**.

---

## 1. Staging API env (names only)

Edit **`~/vergeo5-api-staging.env`** on the staging host (see `infra/staging/.env.staging.example`). Set **names only** below — never paste token values into tickets, PRs, or chat.

| Variable                        | Purpose                                                                                                             |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `WHATSAPP_ACCESS_TOKEN`         | Permanent system-user token (`WHATSAPP_TOKEN` is an accepted alias; prefer `WHATSAPP_ACCESS_TOKEN` per setup guide) |
| `WHATSAPP_APP_SECRET`           | Meta app secret for `X-Hub-Signature-256` on inbound POSTs (fail-closed without it)                                 |
| `WHATSAPP_WEBHOOK_VERIFY_TOKEN` | Meta GET challenge verify token                                                                                     |
| `WHATSAPP_PHONE_NUMBER_ID`      | Cloud API phone-number ID for sends                                                                                 |

Also required for this sweep (not WhatsApp-specific):

| Variable                     | Purpose                                                                                                                                                             |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ENV`                        | Must be `staging`                                                                                                                                                   |
| `STAGING_ALLOW_OUTBOUND`     | `true` for the duration of the test window only                                                                                                                     |
| `STAGING_OUTBOUND_ALLOWLIST` | Comma-separated allowlist — see §2                                                                                                                                  |
| `SUPABASE_URL` / keys        | Staging project only                                                                                                                                                |
| `WHATSAPP_SEND_ENABLED`      | Master kill switch. Must be exactly `true` for any WhatsApp send; unset or anything else = no sends (fail closed)                                                   |
| `WHATSAPP_PROD_ALLOWLIST`    | Comma-separated E.164 numbers that may receive WhatsApp. For this sweep: King's number only. Unset/empty = nobody. **Never `*`** during a test (`*` means everyone) |

---

## 2. Verify outbound allowlist **before** API restart

Merged guard ([#1547](https://github.com/KaluMuso/Convergeo/pull/1547)): when `ENV=staging` and `STAGING_ALLOW_OUTBOUND=true`, adapters only send if the recipient is listed in `STAGING_OUTBOUND_ALLOWLIST`. Empty or missing list = **fail closed** (permanent failure, no retries to random staging numbers).

**Before restarting the API**, open `~/vergeo5-api-staging.env` and confirm:

1. `STAGING_ALLOW_OUTBOUND=true` is intentional for this window.
2. `STAGING_OUTBOUND_ALLOWLIST` contains **only** King's number (his own test phone). No other phones or emails.
3. No production Supabase or API host identifiers appear in the file (`infra/staging/redeploy-api-staging.sh` enforces part of this on deploy).

| Allowlist check                                                                     | Pass |
| ----------------------------------------------------------------------------------- | ---- |
| Exactly one recipient (King's test phone)                                           |      |
| `WHATSAPP_PROD_ALLOWLIST` lists only King's number, no `*`                          |      |
| `WHATSAPP_SEND_ENABLED=true` is intentional for this window and will be unset after |      |
| No stray commas / second numbers / test emails                                      |      |
| `STAGING_ALLOW_OUTBOUND` will be turned off again after the sweep                   |      |

---

## 3. Restart staging API + health

From the repo on the staging host (or with `redeploy-api-staging.sh` copied):

```bash
# Replace <git-sha> with the staging image you intend to exercise (full 40-char SHA).
infra/staging/redeploy-api-staging.sh <git-sha>
```

Public checks (from any machine):

```bash
curl -fsS https://api.staging.vergeo5.com/healthz
curl -fsS https://api.staging.vergeo5.com/readyz
curl -fsS https://api.staging.vergeo5.com/fingerprint
```

| Step                                                | Pass |
| --------------------------------------------------- | ---- |
| `redeploy-api-staging.sh` exits 0                   |      |
| `/healthz` returns 200                              |      |
| `/readyz` returns 200                               |      |
| `/fingerprint` shows `env: staging` (or equivalent) |      |

---

## 4. Outbound order walkthrough (King's number)

1. On **staging customer** (Preview or `customer.staging.vergeo5.com` when wired), place a **COD or sandbox Mobile Money** test order using King's profile/checkout phone (his test phone) (use synthetic staging catalog — `scripts/seed_staging.py` personas if needed).
2. In **staging vendor**, confirm/accept the order so the customer lifecycle notification fires.
3. On King's WhatsApp, expect:
   - **Vendor leg:** utility template **`vendor_new_order`** (maps from internal `order_placed`).
   - **Customer leg:** utility template **`order_confirmed`** (seller accepted — often called "order accepted" in ops language; there is no separate `order_accepted` template name in the registry).

4. Inspect the DB (read-only) — from a trusted machine with staging session pooler URL:

```bash
ENV=staging \
  SUPABASE_URL=https://iyasmrmbcrvlfxpzescb.supabase.co \
  STAGING_SUPABASE_DB_URL='<staging-session-pooler-dsn>' \
  uv run --project services/api python3 scripts/ops/staging_whatsapp_outbox.py '<the test phone number>'
```

Confirm recent `notification_outbox` rows show `channel=whatsapp`, templates `vendor_new_order` / `order_confirmed`, `status=sent` (or `failed` with a visible reason — fix before continuing).

| Outbound test                                             | Pass |
| --------------------------------------------------------- | ---- |
| `vendor_new_order` received on King's handset             |      |
| `order_confirmed` received on King's handset              |      |
| Outbox script shows matching rows, masked phone in output |      |
| No messages delivered to numbers outside the allowlist    |      |

---

## 5. Inbound test (temporary Meta webhook → staging)

**Window:** Only while actively testing. **Must** complete §6 before the next production deploy.

1. Meta Developer / WhatsApp → Configuration → Webhook callback URL:  
   `https://api.staging.vergeo5.com/webhooks/whatsapp`  
   Verify token = same value as `WHATSAPP_WEBHOOK_VERIFY_TOKEN` on staging.
2. Subscribe to **`messages`** (and delivery statuses if not already).
3. From King's handset, send a normal text message **to the business number +260 951 537 030** (e.g. `staging inbound test <date>`).
4. Confirm:
   - API logs show inbound handling (no 403 on signature — `WHATSAPP_APP_SECRET` must match Meta).
   - `scripts/ops/staging_whatsapp_outbox.py '<the test phone number>'` lists a new row in **`whatsapp_inbound_messages`** (table created by the inbound migration on staging; flag `whatsapp_inbound` must be ON on staging). The API rejects unsigned posts with 403 and only stores signed ones, so a stored row proves the signature check passed.

| Inbound test                                    | Pass |
| ----------------------------------------------- | ---- |
| Meta verify handshake succeeded against staging |      |
| Inbound message row present                     |      |
| No 403 on the POST (signature accepted)         |      |

---

## 6. Restore production Meta callback (before the next production deploy)

In Meta WhatsApp Configuration, set the callback back to production:

**`https://api.vergeo5.com/webhooks/whatsapp`**

Re-run the GET verify challenge if Meta prompts. Do **not** leave staging pointed at production traffic through a production deploy.

| Step                                                                                            | Pass |
| ----------------------------------------------------------------------------------------------- | ---- |
| Production callback URL restored                                                                |      |
| Verify token still matches production `~/vergeo5-api.env` (names only — King rotates if needed) |      |

---

## 7. Pass / fail summary

| ID  | Step                                                             | Result (pass/fail) | Notes |
| --- | ---------------------------------------------------------------- | ------------------ | ----- |
| P0  | Preconditions                                                    |                    |       |
| P1  | Env vars set (names only)                                        |                    |       |
| P2  | Allowlist only King, before restart                              |                    |       |
| P3  | API restart + health                                             |                    |       |
| P4  | Order outbound WhatsApp (`vendor_new_order` + `order_confirmed`) |                    |       |
| P5  | Inbound logged + signature verified                              |                    |       |
| P6  | Meta callback restored to production                             |                    |       |

**Overall:** ☐ PASS · ☐ FAIL

---

## 8. Rollback

Execute in order if anything fails or after the test window:

1. **`WHATSAPP_SEND_ENABLED`** — unset it (or set `false`) in `~/vergeo5-api-staging.env`: this is the master switch and stops every WhatsApp send at once.
2. **`WHATSAPP_PROD_ALLOWLIST`** — clear it (never leave `*` set).
3. **`STAGING_ALLOW_OUTBOUND`** — remove or set `false` in `~/vergeo5-api-staging.env`.
4. **`STAGING_OUTBOUND_ALLOWLIST`** — clear or remove.
5. **Meta webhook** — ensure §6 complete (`https://api.vergeo5.com/webhooks/whatsapp`).
6. **API** — recreate the container so the env change applies (a plain restart keeps the old environment), then redeploy previous known-good SHA: `infra/staging/redeploy-api-staging.sh --rollback` (or redeploy last good SHA from `~/.vergeo5-staging/api-deploy-record`).
7. **Evidence** — attach masked outbox script output (no secrets) to the release thread; do not paste env values.

| Rollback step                                                       | Done |
| ------------------------------------------------------------------- | ---- |
| `WHATSAPP_SEND_ENABLED` unset and `WHATSAPP_PROD_ALLOWLIST` cleared |      |
| Outbound disabled on staging                                        |      |
| Production webhook confirmed                                        |      |
| API healthy on rollback SHA                                         |      |

---

## 9. Local script safety (agents / CI)

- `scripts/ops/staging_whatsapp_outbox.py` is **SELECT-only**; refuses production Supabase project ref.
- Unit tests: `uv run python scripts/ops/test_staging_whatsapp_outbox.py` (from `services/api` cwd: `uv run python ../../scripts/ops/test_staging_whatsapp_outbox.py`).
- Ruff (script path): `uv run ruff check ../../scripts/ops/staging_whatsapp_outbox.py` from `services/api`.

---

## 10. Production: before widening past King's own numbers

Production sending stays limited to King's two numbers (`WHATSAPP_PROD_ALLOWLIST` lists only them) until King says otherwise. Do not set `WHATSAPP_PROD_ALLOWLIST=*` or add other recipients until all of these are true at the exact heads being deployed:

| Gate                                                                                                                                                                       | Pass |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- |
| Marketing consent fails closed (#1732 merged and Codex-clean)                                                                                                              |      |
| STOP/START ledger ordering (#1702 merged, its migration pushed, Codex-clean)                                                                                               |      |
| Atomic outbox claim and uncertain-send parking (#1731 merged, Codex-clean)                                                                                                 |      |
| Staging sweep above passed (P0–P6)                                                                                                                                         |      |
| Rollback rehearsed: unset `WHATSAPP_SEND_ENABLED`, **recreate** the container from the pinned deployed image (a plain restart keeps the old environment), confirm no sends |      |

**Production rollback (fastest first):** unset `WHATSAPP_SEND_ENABLED` in `~/vergeo5-api.env` and **recreate** the API container from the pinned deployed image via `infra/redeploy-api.sh` (a plain restart keeps the old environment, so sends would continue; every WhatsApp send stops; the fallback chain sends email instead; SMS fallback is off). Then narrow `WHATSAPP_PROD_ALLOWLIST` back to King's numbers.
