# QA audit — Database (migrations + tests)

**Scope:** Static review of `supabase/migrations/` (224 SQL files, replayed in lexicographic order) and `services/api/tests/rls/` + related schema/money tests.  
**Out of scope:** No database connection, no writes, no migration edits.  
**Repo identity at audit:** branch `cursor/qa-audit-database-05c8`, `HEAD` `9515ff892f7377be839ad4246e6542d3bb118db5`.  
**Method:** Migration-chain replay for final catalog state; cross-check against RLS matrix tests where they exist.

---

## Executive summary

| Area                                                                             | Verdict                                                                                                                                                               |
| -------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| RLS enabled on `public` base tables                                              | **Pass** — all 221 `public.*` tables created in-chain have RLS enabled; one `private.*` manifest table does not                                                       |
| Permissive `USING (true)` / `WITH CHECK (true)` for client roles                 | **Pass** — no active `anon`/`authenticated` write policies with `true` predicates                                                                                     |
| Defence-in-depth: grants without matching need for `20261206040000`-style revoke | **Gaps** — several server-only tables still grant `INSERT`/`UPDATE`/`DELETE` to `authenticated` while RLS has no client write policies                                |
| `SECURITY DEFINER` + `search_path`                                               | **Pass** — chain ends with pinned `search_path` on hardened functions (incl. S12 + private RLS helpers)                                                               |
| `SECURITY DEFINER` authz                                                         | **Mixed** — money/settlement paths are service-role-only; some `public` definer RPCs rely on execute revocation + API-only calls (documented)                         |
| FK / uniqueness (orders, payments, payouts, coupons, reviews, invoices)          | **Mostly pass** — notable partial-unique patterns; no unique on `payouts.lenco_reference` at initial create (added later)                                             |
| Ledger invariants                                                                | **Partial at DB** — zero-sum postings + several mutex/idempotency indexes; escrow/commission **splits are not DB-guaranteed** across arbitrary inserts (service_role) |
| `packages/types/src/db.ts` vs migrations                                         | **Pass (table count)** — 221 public tables in both; CI typegen still documents an older 135-input manifest in places                                                  |
| Additive / reversible (CLAUDE.md)                                                | **Mostly pass** — documented irreversible data migrations and a few intentional no-down rewrites                                                                      |

Each finding below: **severity**, **location**, repro **steps**, **expected vs actual**, and a **read-only SQL** probe for staging.

---

## 1. Row level security and policies

### DB-RLS-001 — `private.rate_counter_scope_manifest` has no RLS

| Field           | Value                                                                                                                                                                                                |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Medium                                                                                                                                                                                               |
| **Migration**   | `supabase/migrations/20260813160000_rate_counter_scope_manifest.sql:9-11`                                                                                                                            |
| **Steps**       | 1. Replay migrations. 2. Inspect `private.rate_counter_scope_manifest`.                                                                                                                              |
| **Expected**    | Every application table in the chain has RLS enabled (project convention).                                                                                                                           |
| **Actual**      | Table is created and seeded; schema `private` is revoked from `public, anon, authenticated`, but **RLS is never enabled** on the manifest table.                                                     |
| **Staging SQL** | `SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'private' AND c.relname = 'rate_counter_scope_manifest';` |

---

### DB-RLS-002 — Defence in depth: `checkout_groups` grants writes without any client write policy

| Field           | Value                                                                                                                                                                                                                                                                                                                                     |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | High                                                                                                                                                                                                                                                                                                                                      |
| **Migration**   | `supabase/migrations/0005_orders.sql:280-288` (policies), `:496` (grants); reaffirmed in `20261113070000_checkout_fulfilment_choices.sql:10-11`                                                                                                                                                                                           |
| **Steps**       | 1. Confirm only `checkout_groups_customer_select` exists for clients. 2. Inspect table privileges for `authenticated`.                                                                                                                                                                                                                    |
| **Expected**    | Same posture as `user_roles` / `audit_log` after `20261206040000`: RLS denies writes **and** grants do not include client `INSERT`/`UPDATE`/`DELETE` (TRUNCATE bypasses RLS).                                                                                                                                                             |
| **Actual**      | `GRANT SELECT, INSERT, UPDATE, DELETE` on `public.checkout_groups` to `authenticated`; **no** `INSERT`/`UPDATE`/`DELETE` policies for client roles. RLS blocks writes today; a future permissive policy or mistake would expose checkout mutation.                                                                                        |
| **Staging SQL** | `SELECT policyname, cmd, roles::text, qual, with_check FROM pg_policies WHERE schemaname = 'public' AND tablename = 'checkout_groups'; SELECT grantee, privilege_type FROM information_schema.role_table_grants WHERE table_schema = 'public' AND table_name = 'checkout_groups' AND grantee IN ('anon', 'authenticated') ORDER BY 1, 2;` |

---

### DB-RLS-003 — Defence in depth: `stock_reservations` client write grants, zero client policies

| Field           | Value                                                                                                                                                                                                                                                |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | High                                                                                                                                                                                                                                                 |
| **Migration**   | `supabase/migrations/0005_orders.sql:458-459`, `:502`                                                                                                                                                                                                |
| **Steps**       | Review policies and grants on `stock_reservations`.                                                                                                                                                                                                  |
| **Expected**    | Server-only table: no client write grants (matrix documents client `SELECT` with zero rows; writes service-only).                                                                                                                                    |
| **Actual**      | Comment states zero client policies; **`GRANT SELECT, INSERT, UPDATE, DELETE` to `authenticated`** remains. RLS denies non-service writes; grants widen blast radius if a write policy is added.                                                     |
| **Staging SQL** | `SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = 'stock_reservations'; SELECT grantee, privilege_type FROM information_schema.role_table_grants WHERE table_name = 'stock_reservations' AND grantee = 'authenticated';` |

---

### DB-RLS-004 — Defence in depth: `reconciliation_reports` write grants without write policies

| Field           | Value                                                                                                                                                                                                                            |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | High                                                                                                                                                                                                                             |
| **Migration**   | `supabase/migrations/0018_reconciliation_reports.sql:34-44`                                                                                                                                                                      |
| **Steps**       | Compare policies vs grants.                                                                                                                                                                                                      |
| **Expected**    | Admin read-only via RLS; **no** client write grants.                                                                                                                                                                             |
| **Actual**      | Only `reconciliation_reports_admin_select`; **`GRANT SELECT, INSERT, UPDATE, DELETE` to `authenticated`**. Not included in D1 revoke lists (`20261115140100`).                                                                   |
| **Staging SQL** | `SELECT policyname, cmd FROM pg_policies WHERE tablename = 'reconciliation_reports'; SELECT privilege_type FROM information_schema.role_table_grants WHERE table_name = 'reconciliation_reports' AND grantee = 'authenticated';` |

---

### DB-RLS-005 — Defence in depth: `ticket_transfers` write grants, server-only writes by design

| Field           | Value                                                                                                               |
| --------------- | ------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Medium                                                                                                              |
| **Migration**   | `supabase/migrations/0026_ticket_transfers.sql:67-71`                                                               |
| **Steps**       | Read policy comments vs grants.                                                                                     |
| **Expected**    | Grants align with “no client write policies” posture.                                                               |
| **Actual**      | Explicit comment: no insert/update/delete policies; **`GRANT … INSERT, UPDATE, DELETE` to `authenticated`** anyway. |
| **Staging SQL** | Same pattern as DB-RLS-004 with `tablename = 'ticket_transfers'`.                                                   |

---

### DB-RLS-006 — `invoice_counters_admin_all` survives D1 grant revokes

| Field           | Value                                                                                                                                                                                                                                                                                    |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Medium                                                                                                                                                                                                                                                                                   |
| **Migration**   | `supabase/migrations/0006_money.sql:427-432`, `:453-454`; D1 revoke `20261115140100_admin_direct_writes_read_only.sql:176` (grants only)                                                                                                                                                 |
| **Steps**       | 1. List policies on `invoice_counters`. 2. Compare to money-table treatment in `20261115140000`.                                                                                                                                                                                         |
| **Expected**    | Admin **select** policy only; write grants revoked from `authenticated` (as D1 did for `invoice_counters`).                                                                                                                                                                              |
| **Actual**      | D1 revokes client write **grants**, but **`invoice_counters_admin_all` (`FOR ALL` + `has_role('admin')`)** was **not** converted to `_admin_select` (not in D1 policy foreach). Admin writes are blocked today by missing grants; policy still authorizes admin writes if grants return. |
| **Staging SQL** | `SELECT policyname, cmd, qual, with_check FROM pg_policies WHERE tablename = 'invoice_counters'; SELECT has_table_privilege('authenticated', 'public.invoice_counters', 'INSERT');`                                                                                                      |

---

### DB-RLS-007 — Permissive `true` policies (active, intentional service / public read)

| Field           | Value                                                                                                                                                                                                                            |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low (documentation)                                                                                                                                                                                                              |
| **Migration**   | Examples: `0008_config.sql:305-309` (`commission_rates_select_public` `USING (true)`), `20261115150000_analytics_v2_foundation.sql:67-72` (`service_role` `USING (true)` + `WITH CHECK (true)`)                                  |
| **Steps**       | Inventory active policies with `qual` or `with_check` = `true`.                                                                                                                                                                  |
| **Expected**    | `true` only for scoped **SELECT** (catalog/config) or **service_role-only** tables with grants revoked from clients.                                                                                                             |
| **Actual**      | 17 active policies use `true` on `USING` and/or `WITH CHECK`; **none** attach to `anon`/`authenticated` **write** commands. Analytics tables revoke client grants (`analytics_event_log` lines 77-78).                           |
| **Staging SQL** | `SELECT schemaname, tablename, policyname, roles, cmd, qual = 'true' AS using_true, with_check = 'true' AS check_true FROM pg_policies WHERE schemaname = 'public' AND (qual = 'true' OR with_check = 'true') ORDER BY 1, 2, 3;` |

---

### DB-RLS-008 — RLS test matrix vs `checkout_groups` grants

| Field           | Value                                                                                                                                                                                                                                                                                            |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Severity**    | Improvement                                                                                                                                                                                                                                                                                      |
| **Migration**   | `0005_orders.sql:496` vs `services/api/tests/rls/test_matrix.py:812-836`                                                                                                                                                                                                                         |
| **Steps**       | Compare matrix expectations (`CUSTOMER` `update`/`delete` → `permit`) with migration policies (select-only).                                                                                                                                                                                     |
| **Expected**    | Matrix documents effective behaviour (RLS should deny writes).                                                                                                                                                                                                                                   |
| **Actual**      | Matrix marks `update`/`delete` as `permit` for several personas on `checkout_groups`, while migrations define **no** write policies — likely probing **grant** presence, not successful writes. No dedicated revoke test like `test_audit_roles_client_writes_revoked.py` for `checkout_groups`. |
| **Staging SQL** | `SET ROLE authenticated; SET request.jwt.claims = '{"sub":"<customer-uuid>"}'; UPDATE public.checkout_groups SET status = status WHERE customer_id = '<customer-uuid>';` (expect RLS violation or 0 rows, not silent success).                                                                   |

---

## 2. SECURITY DEFINER functions

### DB-DEF-001 — Public boolean helpers kept executable for RLS (`clip_vendor_in_pilot`, `product_class_customer_released`)

| Field           | Value                                                                                                                                                                                                           |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low (accepted risk; documented)                                                                                                                                                                                 |
| **Migration**   | `20261129180000_sec_s12_function_hardening.sql:9-16`; move `20261206050000_rls_helper_functions_private_schema.sql`                                                                                             |
| **Steps**       | Trace EXECUTE grants and policy references.                                                                                                                                                                     |
| **Expected**    | Helpers used inside RLS must be callable by querying role; implementation hardened in `private` with public wrappers service-only where possible.                                                               |
| **Actual**      | S12 documents deliberate `anon`/`authenticated` EXECUTE on legacy public functions; later migration moves bodies to `private` and closes public RPC (down migration comments show restore of public grants).    |
| **Staging SQL** | `SELECT p.proname, pg_catalog.array_agg(DISTINCT grantee::text) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace LEFT JOIN information_schema.routine_privileges rp ON rp.specific_name = p.proname |     | '_' |     | p.oid WHERE n.nspname IN ('public','private') AND p.proname IN ('clip_vendor_in_pilot','product_class_customer_released') GROUP BY 1;` |

---

### DB-DEF-002 — Settlement / ledger writers are definer + service_role execute only

| Field           | Value                                                                                                                                                                                  |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (verification)                                                                                                                                                             |
| **Migration**   | e.g. `20261107150000_prepaid_settlement_platform_fee_leg.sql:336-338` (`apply_prepaid_collection_success`)                                                                             |
| **Steps**       | Confirm `REVOKE` from `anon`/`authenticated` and `GRANT` to `service_role` on settlement functions.                                                                                    |
| **Expected**    | No browser-role execute on paths that post ledger rows.                                                                                                                                |
| **Actual**      | Pattern matches across prepaid/service settlement migrations; aligned with `test_admin_money_tables_read_only.py` and `test_privileged_function_grants.py` (not re-run in this audit). |
| **Staging SQL** | `SELECT routine_name, grantee, privilege_type FROM information_schema.routine_privileges WHERE routine_schema = 'public' AND routine_name = 'apply_prepaid_collection_success';`       |

---

### DB-DEF-003 — `enforce_ledger_transaction_balance` granted to `authenticated`

| Field           | Value                                                                                                                                                                        |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low                                                                                                                                                                          |
| **Migration**   | `supabase/migrations/0006_money.sql:456-457`                                                                                                                                 |
| **Steps**       | Check execute grants on trigger function.                                                                                                                                    |
| **Expected**    | Trigger functions not directly invokable by clients.                                                                                                                         |
| **Actual**      | `GRANT EXECUTE … TO authenticated, service_role` on balance trigger function (trigger still fires only on `ledger_postings` DML). Low practical risk; unnecessary privilege. |
| **Staging SQL** | `SELECT has_function_privilege('authenticated', 'public.enforce_ledger_transaction_balance()', 'EXECUTE');`                                                                  |

---

## 3. Foreign keys, indexes, and uniqueness

### DB-IDX-001 — Payments: at-most-one success per checkout (partial unique)

| Field           | Value                                                                                                                             |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                            |
| **Migration**   | `supabase/migrations/0062_payments_checkout_success_uniq.sql:29-31`                                                               |
| **Steps**       | Confirm partial unique index exists after replay.                                                                                 |
| **Expected**    | Cannot insert two `payments.status = 'success'` for same `checkout_group_id`.                                                     |
| **Actual**      | Index `payments_checkout_group_success_uniq` on `(checkout_group_id) WHERE status = 'success'`.                                   |
| **Staging SQL** | `SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'payments' AND indexname = 'payments_checkout_group_success_uniq';` |

---

### DB-IDX-002 — Payouts: `lenco_reference` uniqueness added after initial schema

| Field           | Value                                                                                                               |
| --------------- | ------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low                                                                                                                 |
| **Migration**   | `0006_money.sql:83-84` (no unique) → `20260813063754_event_strategy_completion_foundation.sql:193-194`              |
| **Steps**       | Compare initial `payouts` DDL to later index.                                                                       |
| **Expected**    | Idempotent payout references cannot duplicate.                                                                      |
| **Actual**      | Base migration allows duplicate `lenco_reference`; later migration adds `payouts_lenco_reference_key` unique index. |
| **Staging SQL** | `SELECT indexname FROM pg_indexes WHERE tablename = 'payouts' AND indexdef ILIKE '%lenco_reference%';`              |

---

### DB-IDX-003 — Ledger transaction idempotency (partial unique)

| Field           | Value                                                                                                                                |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| **Severity**    | Improvement (positive)                                                                                                               |
| **Migration**   | `supabase/migrations/0015_ledger_idempotency.sql:8-10`                                                                               |
| **Steps**       | Verify partial unique on `ledger_transactions.idempotency_key`.                                                                      |
| **Expected**    | At-most-one row per non-null business key.                                                                                           |
| **Actual**      | `ledger_transactions_idempotency_key_key` partial unique index present.                                                              |
| **Staging SQL** | `SELECT indexdef FROM pg_indexes WHERE tablename = 'ledger_transactions' AND indexname = 'ledger_transactions_idempotency_key_key';` |

---

### DB-IDX-004 — Reviews uniqueness (product vs service)

| Field           | Value                                                                                                                                         |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                                        |
| **Migration**   | `0007_trust_ops.sql:19` (`reviews_order_item_id_key`); `0054_service_reviews.sql:29` (`service_reviews_job_id_key`)                           |
| **Steps**       | Confirm constraints in catalog.                                                                                                               |
| **Expected**    | One product review per order line; one service review per completed job.                                                                      |
| **Actual**      | Unique constraints present as designed.                                                                                                       |
| **Staging SQL** | `SELECT conname, contype FROM pg_constraint WHERE conrelid = 'public.reviews'::regclass AND contype = 'u';` (and same for `service_reviews`). |

---

### DB-IDX-005 — Coupons: code + per-checkout redemption

| Field           | Value                                                                                                                 |
| --------------- | --------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                |
| **Migration**   | `20261116100000_coupons_gifts_birthdays.sql:226`, `:260`                                                              |
| **Steps**       | Verify `coupons_code_key` and `coupon_redemptions_coupon_checkout_key`.                                               |
| **Expected**    | No duplicate codes; one redemption row per coupon per checkout.                                                       |
| **Actual**      | Unique index on `coupons(code)`; unique constraint on `(coupon_id, checkout_group_id)`.                               |
| **Staging SQL** | `SELECT indexname FROM pg_indexes WHERE tablename IN ('coupons','coupon_redemptions') AND indexdef ILIKE '%unique%';` |

---

### DB-IDX-006 — Invoice numbers: gapless allocator + series uniqueness

| Field           | Value                                                                                                                              |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                             |
| **Migration**   | `0006_money.sql:173` (`invoices_series_no_key`); `next_invoice_no` in `20260924015610_invoice_counter_first_allocation_atomic.sql` |
| **Steps**       | Check invoice constraints and function execute grants.                                                                             |
| **Expected**    | `(series, no)` unique; allocation serialized per series.                                                                           |
| **Actual**      | Unique on invoices; `next_invoice_no` SECURITY DEFINER with execute limited to `service_role` after `0050` / `20260924015610`.     |
| **Staging SQL** | `SELECT conname FROM pg_constraint WHERE conrelid = 'public.invoices'::regclass AND contype = 'u';`                                |

---

### DB-IDX-007 — Refunds: active-row uniqueness evolution

| Field           | Value                                                                                                                               |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low                                                                                                                                 |
| **Migration**   | `0032_refunds_order_unique.sql` → `0065_refunds_source_key_uniq.sql` / `20260815230000_refunds_provider_authority_active_index.sql` |
| **Steps**       | Trace replacement of `refunds_order_id_active_uniq` with `refunds_source_key_active_uniq`.                                          |
| **Expected**    | At-most-one active refund per business source key.                                                                                  |
| **Actual**      | Migration chain drops order-based partial unique and replaces with `source_key` partial unique (Lane 1/2 aware).                    |
| **Staging SQL** | `SELECT indexname, indexdef FROM pg_indexes WHERE tablename = 'refunds' AND indexname LIKE '%active%';`                             |

---

## 4. Ledger and money invariants

### DB-LED-001 — Zero-sum postings (deferred constraint)

| Field           | Value                                                                                                                                  |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                                 |
| **Migration**   | `0006_money.sql:182-214`                                                                                                               |
| **Steps**       | Attempt unbalanced insert via service role (staging only, in transaction rolled back).                                                 |
| **Expected**    | Commit fails when postings for a transaction do not sum to 0 ngwee.                                                                    |
| **Actual**      | Deferred constraint trigger `ledger_postings_zero_sum` on `ledger_postings`.                                                           |
| **Staging SQL** | `SELECT tgname, tgenabled FROM pg_trigger WHERE tgrelid = 'public.ledger_postings'::regclass AND tgname = 'ledger_postings_zero_sum';` |

---

### DB-LED-002 — Escrow / commission / vendor_payable splits enforced in SQL functions, not global constraints

| Field           | Value                                                                                                                                                                                                                                                                                                                                                      |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | High (design boundary)                                                                                                                                                                                                                                                                                                                                     |
| **Migration**   | e.g. `20261107150000_prepaid_settlement_platform_fee_leg.sql:239-289` (`escrow_hold` legs); release paths in service completion / prepaid migrations                                                                                                                                                                                                       |
| **Steps**       | 1. Map all writers to `ledger_postings`. 2. Search for CHECK constraints on account kinds vs amounts.                                                                                                                                                                                                                                                      |
| **Expected**    | DB prevents arbitrary imbalance between `escrow`, `commission_revenue`, `vendor_payable` for all possible inserts.                                                                                                                                                                                                                                         |
| **Actual**      | Only **per-transaction zero-sum** and targeted guards (e.g. `guard_organiser_receivable_not_overdrawn` `20261115210000_event_ticket_integrity.sql:494-498`) apply. **`service_role` can still insert internally consistent but business-wrong ledger** if API/guards are bypassed. Escrow drain mutex: `order_money_gates` (`0059_order_money_gates.sql`). |
| **Staging SQL** | `SELECT kind, count(*) FROM public.ledger_transactions GROUP BY 1 ORDER BY 2 DESC;` and `SELECT la.kind, sum(lp.amount_ngwee) FROM public.ledger_postings lp JOIN public.ledger_accounts la ON la.id = lp.account_id GROUP BY 1;` (analytical; does not prove correctness per order).                                                                      |

---

### DB-LED-003 — Single escrow drain per order (refund vs release)

| Field           | Value                                                                                                                                                                 |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                                                                |
| **Migration**   | `0059_order_money_gates.sql:13-25`                                                                                                                                    |
| **Steps**       | Confirm table RLS + no client policies.                                                                                                                               |
| **Expected**    | At-most-one of `refund` / `release` gate per `order_id`.                                                                                                              |
| **Actual**      | `order_money_gates` PK on `order_id`; RLS forced; zero client policies (service-only).                                                                                |
| **Staging SQL** | `SELECT * FROM public.order_money_gates LIMIT 0;` (privilege check) ; `SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'order_money_gates';` |

---

### DB-LED-004 — Organiser receivable non-overdraw

| Field           | Value                                                                                                        |
| --------------- | ------------------------------------------------------------------------------------------------------------ |
| **Severity**    | Improvement (positive)                                                                                       |
| **Migration**   | `20261115210000_event_ticket_integrity.sql:481-498`                                                          |
| **Steps**       | Review `BEFORE INSERT` trigger on `ledger_postings` for `organiser_receivable`.                              |
| **Expected**    | Cannot post credit that drives organiser receivable negative.                                                |
| **Actual**      | `guard_organiser_receivable_not_overdrawn` enforces balance + new posting ≥ 0.                               |
| **Staging SQL** | `SELECT pg_get_triggerdef(oid) FROM pg_trigger WHERE tgname = 'ledger_postings_organiser_receivable_guard';` |

---

## 5. Schema drift and migration hygiene

### DB-DRF-001 — `packages/types/src/db.ts` table inventory matches migration replay

| Field           | Value                                                                                                                                                         |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement (positive)                                                                                                                                        |
| **Migration**   | N/A (consumer: `packages/types/src/db.ts`)                                                                                                                    |
| **Steps**       | Count `public.Tables` keys vs `CREATE TABLE public.*` after replay.                                                                                           |
| **Expected**    | Typegen includes every public base table from latest migration tip (`20261206140000`).                                                                        |
| **Actual**      | **221** table keys in `db.ts` and **221** `public.*` tables in replay; includes recent objects (e.g. `ai_assist_suggestions`, `taxonomy_slug_presentations`). |
| **Staging SQL** | `SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1;` (compare to repo file).            |

---

### DB-DRF-002 — CI / delivery docs still reference “135 migration inputs” for typegen

| Field           | Value                                                                                                                                                               |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low                                                                                                                                                                 |
| **Migration**   | `docs/delivery/2026-10-01/02_DATABASE_TYPES.txt:2`; repo now has **224** files under `supabase/migrations/`                                                         |
| **Steps**       | Compare `test_schema_convergence.py` `POST_REPAIR_PENDING_VERSIONS` (ends `20261206140000`) to typegen delivery brief.                                              |
| **Expected**    | Single authoritative migration count for qualified typegen.                                                                                                         |
| **Actual**      | Convergence test manifest is current through `20261206140000`; older delivery text still says 135 inputs — documentation drift only if CI already replays full set. |
| **Staging SQL** | `SELECT count(*) FROM supabase_migrations.schema_migrations;` (compare to `ls supabase/migrations \| wc -l`).                                                       |

---

### DB-DRF-003 — Irreversible / no-down migrations (CLAUDE.md rule)

| Field           | Value                                                                                                                                                |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Low                                                                                                                                                  |
| **Migration**   | `20261129110000_scrub_pickup_pin_outbox.sql:12-13` (data destroy); `20261126190000_ask_service_role_auth_role.sql:26-28` (rewrite in place, no down) |
| **Steps**       | Search headers for “Not reversible” / “no down”.                                                                                                     |
| **Expected**    | Every migration reversible **or documented why not**.                                                                                                |
| **Actual**      | Both called out explicitly in-file. Data scrub is intentional one-way.                                                                               |
| **Staging SQL** | N/A (process audit).                                                                                                                                 |

---

### DB-DRF-004 — Additive-only: `DROP TABLE` / `TRUNCATE` usage

| Field           | Value                                                                                                                                                                                  |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Severity**    | Improvement                                                                                                                                                                            |
| **Migration**   | Many migrations include `drop policy if exists` / `drop table if exists` as part of idempotent forward fixes (e.g. D1, webhook hardening)                                              |
| **Steps**       | Grep migration chain for destructive DDL without down comments.                                                                                                                        |
| **Expected**    | Post-M03 additive-only except documented down blocks.                                                                                                                                  |
| **Actual**      | Widespread `DROP POLICY` / `DROP TABLE IF EXISTS` used for **idempotent replay**, usually paired with `Down (manual):` comments in same file. No undocumented mass drops found at tip. |
| **Staging SQL** | N/A                                                                                                                                                                                    |

---

## 6. Test coverage notes (migrations-only complement)

| Area                       | Tests                                                                | Gap                                                                              |
| -------------------------- | -------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| Audit / role table revokes | `test_audit_roles_client_writes_revoked.py`                          | Does not cover `checkout_groups`, `stock_reservations`, `reconciliation_reports` |
| Money table admin writes   | `test_admin_money_tables_read_only.py`                               | Does not include `invoice_counters` admin `FOR ALL` policy shape                 |
| Force RLS D32              | `test_force_rls_d32.py`                                              | Subset of tables only                                                            |
| Matrix completeness        | `test_no_untested_tables.py` + `test_matrix.py`                      | Every public table must appear in `EXPECTATIONS`                                 |
| Ledger/idempotency         | API tests (`test_refund_execute.py`, `test_service_escrow.py`, etc.) | Not exhaustively mapped to each DB constraint in this audit                      |

---

## Findings index (by severity)

| ID         | Severity    | Title                                                                 |
| ---------- | ----------- | --------------------------------------------------------------------- |
| DB-RLS-002 | High        | `checkout_groups` client write grants without write policies          |
| DB-RLS-003 | High        | `stock_reservations` client write grants, no client policies          |
| DB-RLS-004 | High        | `reconciliation_reports` client write grants, select-only policy      |
| DB-LED-002 | High        | Escrow/commission splits not globally constrained at DB               |
| DB-RLS-001 | Medium      | `private.rate_counter_scope_manifest` without RLS                     |
| DB-RLS-005 | Medium      | `ticket_transfers` grants vs server-only policy intent                |
| DB-RLS-006 | Medium      | `invoice_counters_admin_all` not narrowed to select-only              |
| DB-RLS-007 | Low         | Documented `true` policies (service/public read)                      |
| DB-DEF-001 | Low         | RLS boolean helpers (documented S12 exception)                        |
| DB-DEF-003 | Low         | `enforce_ledger_transaction_balance` execute grant to `authenticated` |
| DB-IDX-002 | Low         | Payout `lenco_reference` unique added in later migration              |
| DB-IDX-007 | Low         | Refunds active uniqueness evolution                                   |
| DB-DRF-002 | Low         | Typegen doc migration count stale vs 224 files                        |
| DB-DRF-003 | Low         | Documented irreversible migrations                                    |
| DB-RLS-008 | Improvement | Matrix vs `checkout_groups` grant semantics                           |
| DB-DEF-002 | Improvement | Settlement functions service-role execute pattern                     |
| DB-IDX-001 | Improvement | Partial unique on payment success per checkout                        |
| DB-IDX-003 | Improvement | Ledger idempotency partial unique                                     |
| DB-IDX-004 | Improvement | Review uniqueness constraints                                         |
| DB-IDX-005 | Improvement | Coupon uniqueness                                                     |
| DB-IDX-006 | Improvement | Invoice series uniqueness                                             |
| DB-LED-001 | Improvement | Ledger zero-sum trigger                                               |
| DB-LED-003 | Improvement | `order_money_gates` mutex                                             |
| DB-LED-004 | Improvement | Organiser receivable guard                                            |
| DB-DRF-001 | Improvement | db.ts 221-table parity                                                |
| DB-DRF-004 | Improvement | Additive replay / documented downs                                    |

---

_Audit complete — findings only; no remediation applied._
