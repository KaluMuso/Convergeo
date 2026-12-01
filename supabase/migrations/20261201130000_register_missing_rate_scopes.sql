-- Register rate-counter scopes that API code bumps but no migration ever added to
-- private.rate_counter_scope_manifest. Without them public.bump_rate_counter raises
-- P0001 "invalid rate counter scope: <scope>", which surfaced as a 500 on
-- POST /vendor/payouts/method (reauth_otp_verify, services/api/app/routers/privacy.py).
--
-- Scopes added (all literal scope="..." values in services/api/app that were missing):
--   reauth_otp_verify        privacy.verify_reauth_otp (payout-method change, reauth)
--   write_cart               core/ratelimit_policies.py CART_WRITE
--   write_checkout_step      core/ratelimit_policies.py CHECKOUT_STEP_WRITE
--   analytics_identify_user  core/ratelimit_policies.py ANALYTICS_IDENTIFY
--   social_discover_phones   routers/contacts.py DISCOVER_POLICY
--   social_read              routers/contacts.py READ_POLICY
--   social_write             routers/contacts.py WRITE_POLICY
--   geo_search_vendor        routers/geo.py RATE_SCOPE (fail-open today; silences a warning per call)
--
-- rate_counters_scope_check is rebuilt from the FULL manifest (same pattern as
-- 20261124120000_social_contacts.sql section 9).
--
-- Additive and idempotent. Reversible only while no rate_counters row uses these scopes:
--   delete from private.rate_counter_scope_manifest where scope in (
--     'reauth_otp_verify', 'write_cart', 'write_checkout_step',
--     'analytics_identify_user', 'social_discover_phones', 'social_read',
--     'social_write', 'geo_search_vendor');
--   -- then rebuild rate_counters_scope_check from the manifest (block below).

insert into private.rate_counter_scope_manifest (scope) values
  ('reauth_otp_verify'),
  ('write_cart'),
  ('write_checkout_step'),
  ('analytics_identify_user'),
  ('social_discover_phones'),
  ('social_read'),
  ('social_write'),
  ('geo_search_vendor')
on conflict (scope) do nothing;

do $$
declare
  v_list text;
begin
  select string_agg(quote_literal(scope), ', ' order by scope)
    into v_list
  from private.rate_counter_scope_manifest;
  execute 'alter table public.rate_counters drop constraint if exists rate_counters_scope_check';
  execute format(
    'alter table public.rate_counters add constraint rate_counters_scope_check check (scope in (%s))',
    v_list
  );
end;
$$;
