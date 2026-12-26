-- Register the rate-counter scope used by GET /vendor/orders/export.csv
-- (services/api/app/routers/vendor_order_export.py). Without it
-- public.bump_rate_counter rejects the scope; the API treats that as "limiter
-- unavailable" and lets the export through, so the limit only starts working once
-- this is pushed.
--
-- rate_counters_scope_check is rebuilt from the FULL manifest (same pattern as
-- 20261222161000_whatsapp_vendor_safeguards.sql).
--
-- Additive and idempotent. Reversible while no rate_counters row uses the scope:
--   delete from private.rate_counter_scope_manifest where scope = 'vendor_orders_export';
--   -- then rebuild rate_counters_scope_check from the manifest (block below).

insert into private.rate_counter_scope_manifest (scope) values ('vendor_orders_export')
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
