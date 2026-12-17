-- Opening a dispute and booking the cash of a delivered cash order now share one lock.
--
-- Confirming the cash of an order also releases the shop's earnings, and an open dispute
-- holds that release. The release re-checks disputes inside its own posting transaction
-- under the per-order escrow lock (pg_advisory_xact_lock(hashtext('order_escrow:' || id))).
-- A dispute insert takes the same lock, so it can no longer slip in between the check and
-- the release: one of the two always sees the other.
--
-- Additive only. Reverse: drop trigger disputes_serialize_order_money on public.disputes;
-- drop function public.disputes_serialize_with_order_money();

create or replace function public.disputes_serialize_with_order_money()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  perform pg_advisory_xact_lock(hashtext('order_escrow:' || new.order_id::text));
  return new;
end;
$$;

revoke all on function public.disputes_serialize_with_order_money() from public, anon, authenticated;

drop trigger if exists disputes_serialize_order_money on public.disputes;
create trigger disputes_serialize_order_money
  before insert on public.disputes
  for each row execute function public.disputes_serialize_with_order_money();
