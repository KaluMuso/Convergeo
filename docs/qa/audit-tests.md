# QA audit — Tests

**Area:** automated test suites (no database, no production accounts)  
**Branch:** `cursor/qa-audit-tests-45de` (from `origin/master`)  
**Commit audited:** `4f0b1ac271d8799a1008227ac572e983ef2278a0`  
**When:** 2026-12-10 (Africa/Harare)  
**Where:** Cursor Cloud Agent VM (Linux x86_64, Node via nvm 22, Python 3.12.3; `uv` installed during audit; **`psql` not installed**, **no local Postgres**)

## Commands run

| Suite       | Command                         | Working dir    |
| ----------- | ------------------------------- | -------------- |
| JS/TS tests | `pnpm test`                     | repo root      |
| JS/TS lint  | `pnpm lint`                     | repo root      |
| JS/TS types | `pnpm typecheck`                | repo root      |
| API tests   | `uv run pytest`                 | `services/api` |
| API lint    | `uv run ruff check .`           | `services/api` |
| API types   | `uv run mypy app tests scripts` | `services/api` |

Prerequisite: `pnpm i` (fresh checkout had no `node_modules`). CI shards API tests with `pytest-xdist`; this audit used a **single-process** `uv run pytest` as requested (~3h 9m).

---

## Suite results

### `pnpm test` (turbo)

| Metric             | Value                           |
| ------------------ | ------------------------------- |
| **Exit**           | 0                               |
| **Wall duration**  | 118 s                           |
| **Turbo reported** | 1 m 57.7 s (16 tasks, 0 cached) |
| **Test files**     | 600 passed                      |
| **Tests**          | **4 059 passed**, **1 skipped** |

Per package:

| Package                 | Test files | Passed                | Skipped |
| ----------------------- | ---------- | --------------------- | ------- |
| `@vergeo/observability` | 2          | 52                    | 0       |
| `@vergeo/analytics`     | 6          | 50                    | 0       |
| `@vergeo/i18n`          | 8          | 56                    | 0       |
| `@vergeo/config`        | 7          | 70                    | 0       |
| `@vergeo/auth`          | 11         | 110                   | 0       |
| `@vergeo/ui`            | 73         | 392                   | 0       |
| `@vergeo/types`         | 0          | 0 (`passWithNoTests`) | 0       |
| `admin`                 | 77         | 526                   | 1       |
| `vendor`                | 116        | 905                   | 0       |
| `customer`              | 300        | 1 898                 | 0       |
| **Total**               | **600**    | **4 059**             | **1**   |

### `pnpm lint` (turbo)

| Metric       | Value                                  |
| ------------ | -------------------------------------- |
| **Exit**     | 0                                      |
| **Duration** | 18 s                                   |
| **Tasks**    | 6/6 successful                         |
| **Issues**   | 0 errors, **1 warning** (see findings) |

### `pnpm typecheck` (turbo)

| Metric       | Value            |
| ------------ | ---------------- |
| **Exit**     | 0                |
| **Duration** | 31 s             |
| **Tasks**    | 10/10 successful |

### `uv run pytest`

| Metric        | Value                                            |
| ------------- | ------------------------------------------------ |
| **Exit**      | Non-zero (6 449 errors; **0 failed** assertions) |
| **Duration**  | 11 361.6 s (**3 h 9 m 21 s**)                    |
| **Collected** | 17 768 items (+ 1 deselected at collection)      |
| **Passed**    | 10 818                                           |
| **Skipped**   | 502                                              |
| **Failed**    | 0                                                |
| **Errors**    | 6 449                                            |
| **Warnings**  | 775                                              |

Error buckets (representative `ERROR` lines):

| Bucket                                                                                                              | ERROR count    |
| ------------------------------------------------------------------------------------------------------------------- | -------------- |
| `tests/rls/`                                                                                                        | 5 724          |
| DB-backed integration files (e.g. `test_ticket_*`, `test_pay_at_door`, `test_order_state`, `test_courier_dispatch`) | 725 (combined) |

### `uv run ruff check .`

| Metric       | Value             |
| ------------ | ----------------- |
| **Exit**     | 0                 |
| **Duration** | <1 s              |
| **Result**   | All checks passed |

### `uv run mypy app tests scripts`

| Metric       | Value                         |
| ------------ | ----------------------------- |
| **Exit**     | 0                             |
| **Duration** | 19 s                          |
| **Result**   | Success on 1 087 source files |

---

## Failures and re-run classification

**Assertion failures (`FAILED`):** none in any suite.

### Pytest `ERROR` items (6 449)

All are **fixture/setup errors** from missing **`psql`** and/or unreachable **Postgres** (default `127.0.0.1:54322`). There were **no** test-body assertion failures.

| Sample | File                                                 | Test                                          | Error (abbrev.)                                                                | Re-run                                                  | Class             |
| ------ | ---------------------------------------------------- | --------------------------------------------- | ------------------------------------------------------------------------------ | ------------------------------------------------------- | ----------------- |
| 1      | `tests/test_ticket_purchase.py`                      | `test_failure_release_frees_claimed_capacity` | `FileNotFoundError: 'psql'`                                                    | Same ERROR on second run                                | **Environmental** |
| 2      | `tests/rls/test_matrix.py` (and entire `tests/rls/`) | Session-scoped `db` / `db_url`                | Session fixture errors cascade before `pytest.skip("Postgres not reachable…")` | Not re-run per test (5 724 items, identical root cause) | **Environmental** |
| 3      | `tests/test_vendor_lifecycle_guards.py`              | `TestVendorLifecycleClientGuards::*`          | `psql` / DB unreachable                                                        | Same class as (1)                                       | **Environmental** |

**Flaky:** none observed (no passed→failed flip on re-run).  
**Real product regressions:** none identified in this environment (errors are infra prerequisites, not app assertions).

CI note (from `.github/workflows/ci.yml`): broad shard jobs expect DB-heavy files to **skip** without a database; local `uv run pytest` still **collects and errors** on `tests/rls/` (~5.7k errors) when Postgres/`psql` are absent, so the full command is red and slow even though ~10.8k unit tests pass.

---

## Skipped tests (grouped by reason)

### Frontend (vitest) — 1 skip

| Reason                                                                                      | Count | Location                                |
| ------------------------------------------------------------------------------------------- | ----- | --------------------------------------- |
| `describe.skipIf(!process.env.ADMIN_PRINT_ROUTE_NEEDS)` — optional route-needs snapshot job | 1     | `apps/admin/lib/route-messages.test.ts` |

### API (pytest) — 502 skips

Grouped by skip reason (from `-rs` samples aligned with full run; counts are from the 502 total):

| Reason                                                  | Approx. count | Example files                                                                                                                                               |
| ------------------------------------------------------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Isolated PostgreSQL/PostgREST harness** (Lane D / F2) | ~94           | `tests/lane_d/test_collection_identity_postgrest.py`, `test_f2_cancellation_postgrest.py`, `test_f2_service_funding_postgrest.py`                           |
| **`psql not available`**                                | ~200+         | `test_kyc_state.py`, `test_reviews.py`, `test_order_jobs.py`, `test_catalog.py`, …                                                                          |
| **`Postgres not reachable at …`** (fixture skip)        | ~100+         | Many `*_db.py` modules when skip runs before error paths                                                                                                    |
| **Disposable DB URL / attestation env not set**         | ~150+         | `CART_IDEMPOTENCY_TEST_DATABASE_URL`, `IN_APP_NOTIF_TEST_DATABASE_URL`, `FIXB_TEST_DB_URL`, `SOCIAL_CONTACTS_ISOLATED_DB`, `RBAC acceptance requires… PG17` |
| **Migration/feature gate on local DB**                  | ~26           | `tests/rls/test_cart_merge_atomic.py` — “atomic cart-merge migration is not present on the local database”                                                  |
| **Optional golden / TODO**                              | few           | e.g. `test_ticket_verify.py` — `qr_window_goldens.json` not yet created                                                                                     |

Collection-time deselect: **1** item skipped during collection (pytest reported `17768 items / 1 skipped` at start).

---

## Money / authz / state-machine — failure-path coverage gaps

Static review of `services/api/app` vs `services/api/tests` (happy paths and CI matrices are strong; gaps are **missing or thin negative-path** tests):

### Money

| Area                                                        | Gap                                                                  | Severity in findings |
| ----------------------------------------------------------- | -------------------------------------------------------------------- | -------------------- |
| `refunds/state.py` — `mark_refund_awaiting_payout`          | No test for illegal source status → `refund_invalid_transition`      | High                 |
| `refunds/state.py` — `complete_refund_from_provider_payout` | No tests for wrong status / unknown payout id (`False`, no mutation) | Medium               |
| `refunds/release.py` — `order_funds_released`               | No direct unit tests                                                 | Medium               |
| `payouts/ops_alerts.py`                                     | No dedicated tests for alert helpers                                 | Medium               |
| `rfq/payment_obligations.py`                                | No tests for `can_pay` / missing order                               | Medium               |
| `payments/state.py` — `transition_payment`                  | No failure test for empty `note` validation                          | Low                  |
| `checkout_payment` HTTP                                     | No explicit cross-owner 403/404                                      | Medium               |
| `commissions/engine.py`                                     | Mostly happy-path commission tests                                   | Low                  |

### Authz

| Area                                                  | Gap                                                                             |
| ----------------------------------------------------- | ------------------------------------------------------------------------------- |
| `routers/disputes.py` (customer open, vendor respond) | No HTTP-level wrong-owner / wrong-role denies (unlike `test_admin_disputes.py`) |
| `transition_dispute`                                  | No matrix for legal `(status, event)` with **wrong `actor_role`**               |
| `checkout_payment`                                    | Cross-customer payment not asserted at router                                   |
| `points` redeem                                       | Thin HTTP deny / insufficient-balance coverage                                  |

### State machines

| Machine                             | Gap                                                                |
| ----------------------------------- | ------------------------------------------------------------------ |
| **KYC** — `transition_upgrade_tier` | No tests for invalid tier / inactive vendor / missing approval     |
| **KYC** — `transition_resubmit`     | Thin illegal-from-status coverage vs approve/reject                |
| **Disputes**                        | No actor-matrix negatives; no CAS loser test; thin terminal replay |
| **Payments**                        | No concurrent CAS loser (orders have one)                          |
| **Refunds**                         | See money rows above                                               |

---

## Findings (severity)

| ID  | Severity        | Finding                                                                                                                                                                                                                                                                                       |
| --- | --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F1  | **Critical**    | Bare `uv run pytest` without local Postgres + `psql` produces **6 449 ERRORs** (5 724 in `tests/rls/`) and a **non-green** run over **3+ hours**, despite **10 818 passing** unit tests. RLS session fixtures error instead of skipping when the DB URL hook runs before reachability checks. |
| F2  | **High**        | **Dispute state machine:** no failure-path tests for **wrong actor** on legal transitions; customer/vendor dispute HTTP routes lack IDOR deny tests.                                                                                                                                          |
| F3  | **High**        | **`mark_refund_awaiting_payout`:** no failure-path test for illegal refund status (money state machine guard).                                                                                                                                                                                |
| F4  | **High**        | **`transition_upgrade_tier` (KYC):** no failure-path tests (tier/state machine).                                                                                                                                                                                                              |
| F5  | **Medium**      | **`@vergeo/types`:** `vitest run --passWithNoTests` — zero test files; shared types ship without automated tests.                                                                                                                                                                             |
| F6  | **Medium**      | **Pytest warnings (775):** many `UserWarning: Duplicate Operation ID` from FastAPI OpenAPI generation during tests — noise hides new warnings.                                                                                                                                                |
| F7  | **Medium**      | **Refund provider completion paths** (`complete_refund_from_provider_payout`, `order_funds_released`) under-tested for negative/no-op cases.                                                                                                                                                  |
| F8  | **Medium**      | **`payouts/ops_alerts.py`** and **`rfq/payment_obligations.py`** lack focused failure-path tests.                                                                                                                                                                                             |
| F9  | **Medium**      | **Checkout payment router:** cross-owner authorization denies not covered at HTTP layer.                                                                                                                                                                                                      |
| F10 | **Low**         | **`pnpm lint`:** `admin` app warning — unused `locale` in `CategoryAiAssistPanel.tsx` (`unused-imports/no-unused-vars`).                                                                                                                                                                      |
| F11 | **Low**         | **Turbo:** warnings `no output files found for task *#test` / `*#build` (artifact config).                                                                                                                                                                                                    |
| F12 | **Low**         | **`admin` vitest:** one skip unless `ADMIN_PRINT_ROUTE_NEEDS` is set (intentional opt-in).                                                                                                                                                                                                    |
| F13 | **Improvement** | Document **local API test prerequisites** (`psql`, Supabase local or disposable URLs, env vars for DB suites) so `uv run pytest` behavior matches CI shard expectations (skip vs error).                                                                                                      |
| F14 | **Improvement** | **Cloud/dev parity:** install/document `uv`, `psql`, and optional Postgres for agents running the full API suite; use CI’s sharded/`pytest-xdist` flow for feedback time.                                                                                                                     |
| F15 | **Improvement** | **`payments/state`:** add concurrent CAS loser and empty-`note` validation failure tests for parity with `test_order_state.py`.                                                                                                                                                               |

---

## Summary

| Suite                  | Pass        | Fail              | Skip | Duration    |
| ---------------------- | ----------- | ----------------- | ---- | ----------- |
| `pnpm test`            | 4 059       | 0                 | 1    | 118 s       |
| `pnpm lint`            | 6 packages  | 0 errors (1 warn) | —    | 18 s        |
| `pnpm typecheck`       | 10 packages | 0                 | —    | 31 s        |
| `uv run pytest`        | 10 818      | 0                 | 502  | 3 h 9 m     |
| `uv run pytest` errors | —           | —                 | —    | 6 449 (env) |
| `uv run ruff check`    | ✓           | 0                 | —    | <1 s        |
| `uv run mypy`          | 1 087 files | 0                 | —    | 19 s        |

**Action:** no test changes in this audit (findings only). Sonnet review before merge.
