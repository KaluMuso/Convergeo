-- P0: browser roles could read vendors' Mobile Money payout numbers.
--
-- Found 11 Dec 2026 (read-only prod check). anon and authenticated hold table-level SELECT
-- on public.vendors, and policy vendors_public_active_select lets everyone (role public)
-- read every active vendor row. So anyone with the public key could run
--   GET /rest/v1/vendors?select=payout_msisdn,contact_phone,contact_email
-- and read every active vendor's payout number, contact details, payout hold and caps.
-- The same table-level SELECT exists on kyc_records and intake_vendor_bindings, where
-- RLS currently hides the rows from anon but not from the column grants' point of view.
--
-- Fix (privilege level, so it holds even if a policy is later loosened):
--   * vendors: revoke table SELECT from anon and authenticated, then grant column SELECT
--     on every column EXCEPT the private ones: payout_msisdn, payout_rail,
--     payout_hold_until, contact_email, contact_phone, whatsapp_msisdn, caps_snapshot.
--     owner_user_id, status, id etc. stay readable because RLS policies on other tables
--     and the owner lookups (follows, route capabilities) evaluate them as the caller.
--     Owners, admins and the shop page get the private values through the API
--     (service_role), which is not affected by these grants.
--   * vendors: revoke INSERT and UPDATE from anon (it has no write policy; owners keep
--     their guarded writes, see 20261128000000).
--   * kyc_records: revoke all from anon; authenticated loses SELECT on momo_name_match
--     and reviewer_notes (owner/admin reads go through the API).
--   * intake_vendor_bindings: service_role only, as designed in 0073. Revoke all from
--     anon and authenticated.
-- New vendors columns are NOT auto-granted to browser roles (safe default); a column
-- that must be browser-readable needs an explicit GRANT SELECT (col).
--
-- Idempotent. Not data-destructive. Reversal (restores the exposure, do not run casually):
--   grant select on public.vendors to anon, authenticated;
--   grant insert, update on public.vendors to anon;
--   grant select on public.kyc_records to anon, authenticated;
--   grant select, update on public.intake_vendor_bindings to anon, authenticated;

do $$
declare
  private_vendor_cols constant text[] := array[
    'payout_msisdn', 'payout_rail', 'payout_hold_until', 'contact_email',
    'contact_phone', 'whatsapp_msisdn', 'caps_snapshot'
  ];
  private_kyc_cols constant text[] := array['momo_name_match', 'reviewer_notes'];
  cols text;
begin
  revoke all on table public.vendors from anon;
  revoke select on table public.vendors from authenticated;
  select string_agg(quote_ident(attname), ', ' order by attnum) into cols
    from pg_attribute
   where attrelid = 'public.vendors'::regclass
     and attnum > 0 and not attisdropped
     and attname <> all (private_vendor_cols);
  execute format('grant select (%s) on table public.vendors to anon, authenticated', cols);

  revoke all on table public.kyc_records from anon;
  revoke select on table public.kyc_records from authenticated;
  select string_agg(quote_ident(attname), ', ' order by attnum) into cols
    from pg_attribute
   where attrelid = 'public.kyc_records'::regclass
     and attnum > 0 and not attisdropped
     and attname <> all (private_kyc_cols);
  execute format('grant select (%s) on table public.kyc_records to authenticated', cols);

  revoke all on table public.intake_vendor_bindings from anon, authenticated;
end
$$;

