-- Register rate-counter scope for GET /vendor/export/orders-payouts.
-- Without this, bump_rate_counter raises P0001 and export returns 500 after the limit path runs.
--
-- Reversible while no rate_counters row uses vendor_export_orders_payouts:
--   delete from private.rate_counter_scope_manifest where scope = 'vendor_export_orders_payouts';
--   -- rebuild rate_counters_scope_check from manifest (block below).

insert into private.rate_counter_scope_manifest (scope) values
  ('vendor_export_orders_payouts')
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