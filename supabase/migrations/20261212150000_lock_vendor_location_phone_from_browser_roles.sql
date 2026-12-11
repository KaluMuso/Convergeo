-- Follow-up to 20261212030000: vendor_locations.phone_e164 was readable by the public key.
--
-- Found 11 Dec 2026 (read-only prod audit of phone/contact columns). Policy
-- vendor_locations_public_active_select lets role public read every active location of an
-- active vendor, and anon/authenticated hold table-level SELECT, so phone_e164 (a vendor's
-- branch phone) was readable with the public key. Prod holds 0 phone numbers there today, so
-- nothing has leaked; this closes the door before vendors start filling it in.
-- Browser apps never read vendor_locations or phone_e164 directly; the shop page, owners
-- and admins get it through the API (service_role), which these grants do not affect.
--
-- Fix: revoke table SELECT from anon and authenticated, then grant column SELECT on every
-- column except phone_e164. Coordinates, address and landmark stay public (pickup UX).
-- New columns are not auto-granted to browser roles (safe default).
--
-- Idempotent, not data-destructive. Reversal (restores the exposure, do not run casually):
--   grant select on public.vendor_locations to anon, authenticated;

do $$
declare
  cols text;
begin
  revoke select on table public.vendor_locations from anon, authenticated;
  select string_agg(quote_ident(attname), ', ' order by attnum) into cols
    from pg_attribute
   where attrelid = 'public.vendor_locations'::regclass
     and attnum > 0 and not attisdropped
     and attname <> 'phone_e164';
  execute format(
    'grant select (%s) on table public.vendor_locations to anon, authenticated', cols);
end
$$;
