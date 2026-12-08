-- #1196 (defence in depth): browser roles keep no write privileges on the audit and
-- role tables.
--
-- Found by the 5 Dec 2026 security review and confirmed read-only on prod and staging
-- on 6 Dec: `anon` and `authenticated` hold ALL table privileges (INSERT, UPDATE,
-- DELETE, TRUNCATE, TRIGGER, REFERENCES) on public.user_roles, public.audit_log and
-- public.config_audit. Row level security is enabled and FORCED on all three and none
-- has a write policy, so PostgREST writes are refused today. But one future permissive
-- policy, or an RLS toggle, would hand a signed-in user write access to user_roles
-- (instant admin) or let them rewrite the audit trail. TRUNCATE is not subject to RLS
-- at all and only the missing PostgREST verb keeps it out of reach.
--
-- This revokes every non-read privilege from anon and authenticated, the same shape as
-- 20261115140000_admin_money_tables_read_only.sql. Nothing that works today changes:
--   * RLS already denies browser-role writes (no write policy exists), so a revoke only
--     turns a policy denial into a permission denial.
--   * Every writer is service_role (BYPASSRLS, its own grants) or a SECURITY DEFINER
--     function owned by postgres (audit_config_change, manage_admin_role,
--     approve_kyc_vendor, ...), none of which depend on the browser roles' grants.
--   * SELECT is kept: config_audit_select_admin lets an admin read config_audit.
--   * supabase_auth_admin (the access-token hook reads user_roles) is not touched.
--
-- Additive in effect (removes privileges only). Idempotent. Reversible:
--   grant insert, update, delete, truncate, references, trigger
--     on public.user_roles, public.audit_log, public.config_audit to anon, authenticated;

revoke insert, update, delete, truncate, references, trigger
  on public.user_roles, public.audit_log, public.config_audit
  from anon, authenticated;
