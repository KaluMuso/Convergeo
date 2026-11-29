-- S12: Supabase Security Advisor clean-up (additive, idempotent, reversible).
--
-- 1. anon_security_definer_function_executable (4 findings):
--    * public.guard_stock_location_identity()  -- trigger guard; triggers fire
--      without caller EXECUTE, so no client role needs it. REVOKED.
--    * public.vendor_licence_is_valid(uuid, text) -- the public badge is served
--      by GET /vendors/{id}/licence-badge, which calls this RPC with the
--      service role. No client calls it directly. REVOKED from anon/authenticated.
--    * public.clip_vendor_in_pilot(uuid) and
--      public.product_class_customer_released(char) are DELIBERATELY KEPT
--      executable by anon/authenticated: they are evaluated inside RLS
--      policies / SQL that anon sessions run (video_clips_pilot_public_gate,
--      variant/option policies, listing guards). Postgres checks EXECUTE for
--      the calling role there, so revoking would break anonymous reads. Both
--      return a single boolean derived from non-sensitive flags. Moving them
--      to a non-exposed schema is a follow-up that needs a typegen refresh.
--
-- 2. function_search_path_mutable (3 findings): pin search_path on
--    private.points_ledger_append_only, public.guard_rate_counters_mutation and
--    public.vendor_listings_made_in_zambia_guard. All three bodies use only
--    pg_catalog built-ins and schema-qualified names (auth.role()).
--
-- Down (reversible):
--   grant execute on function public.guard_stock_location_identity() to public;
--   grant execute on function public.vendor_licence_is_valid(uuid, text) to anon, authenticated;
--   alter function private.points_ledger_append_only() reset search_path;
--   alter function public.guard_rate_counters_mutation() set search_path = public, extensions;
--   alter function public.vendor_listings_made_in_zambia_guard() reset search_path;

-- 1a. Trigger guard: nobody but the owner/service role may call it directly.
revoke all on function public.guard_stock_location_identity() from public;
revoke execute on function public.guard_stock_location_identity()
  from public, anon, authenticated;
grant execute on function public.guard_stock_location_identity()
  to postgres, service_role;

-- 1b. Licence badge: backend-only (service role) via the API route.
revoke all on function public.vendor_licence_is_valid(uuid, text) from public;
revoke execute on function public.vendor_licence_is_valid(uuid, text)
  from public, anon, authenticated;
grant execute on function public.vendor_licence_is_valid(uuid, text)
  to postgres, service_role;

-- 2. Pin search_path.
alter function private.points_ledger_append_only()
  set search_path = pg_catalog, public;
alter function public.guard_rate_counters_mutation()
  set search_path = pg_catalog, public;
alter function public.vendor_listings_made_in_zambia_guard()
  set search_path = pg_catalog, public;
