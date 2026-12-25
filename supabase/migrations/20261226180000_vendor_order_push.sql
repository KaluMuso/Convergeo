-- New-order alerts for the vendor phone app (flag `vendor_order_push`, OFF).
--
-- One row per (order, phone, kind): the once-only key for an alert. Rows are
-- written by public.vendor_order_push_enqueue(), which the API sweeper
-- (POST /internal/dispatch/vendor-push-tick) calls only while the flag is on.
-- No order, payment or checkout write path is touched.
--
-- Only orders with a product line; never tickets or service jobs.
--
--   new_order        the order is waiting for the shop (cash: placed; prepaid:
--                    money received) and became so under 6 hours ago.
--   accept_reminder  still not accepted at half of platform_config
--                    vendor_accept_hours (default 24, so 12 hours), and the
--                    window has not ended.
--
-- The queue holds ids only: no text, buyer details or push tokens.
--
-- Additive only. Reversible:
--   drop function if exists public.vendor_order_push_enqueue(int);
--   drop table if exists public.vendor_push_deliveries;
--   delete from public.feature_flags where flag = 'vendor_order_push';

insert into public.feature_flags (flag, enabled, description) values
  ('vendor_order_push', false,
   'Send new-order and accept-reminder alerts to the vendor phone app')
on conflict (flag) do nothing;

create table public.vendor_push_deliveries (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null references public.orders (id) on delete cascade,
  device_token_id uuid not null references public.device_tokens (id) on delete cascade,
  kind text not null check (kind in ('new_order', 'accept_reminder')),
  status text not null default 'pending'
    check (status in ('pending', 'sending', 'sent', 'failed', 'skipped')),
  attempts int not null default 0 check (attempts between 0 and 50),
  next_attempt_at timestamptz not null default timezone('utc', now()),
  ticket_id text check (ticket_id is null or char_length(ticket_id) <= 100),
  receipt_checked_at timestamptz,
  last_error text check (last_error is null or last_error ~ '^[a-z][a-z0-9_]{0,62}$'),
  sent_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint vendor_push_deliveries_once unique (order_id, device_token_id, kind)
);

create index vendor_push_deliveries_due_idx
  on public.vendor_push_deliveries (next_attempt_at)
  where status in ('pending', 'sending');

create index vendor_push_deliveries_receipt_idx
  on public.vendor_push_deliveries (sent_at)
  where status = 'sent' and receipt_checked_at is null;

create index vendor_push_deliveries_device_idx
  on public.vendor_push_deliveries (device_token_id);

create trigger vendor_push_deliveries_set_updated_at
  before update on public.vendor_push_deliveries
  for each row
  execute function public.set_updated_at();

comment on table public.vendor_push_deliveries is
  'Vendor app alert queue: one row per (order, device token, kind). Service-role only; ids and delivery state.';

alter table public.vendor_push_deliveries enable row level security;
alter table public.vendor_push_deliveries force row level security;

revoke all on public.vendor_push_deliveries from public, anon, authenticated;
grant all on public.vendor_push_deliveries to service_role;

create or replace function public.vendor_order_push_enqueue(p_limit int default 500)
returns int
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_hours int;
  v_inserted int;
begin
  select (value #>> '{}')::int into v_hours
  from public.platform_config
  where key = 'vendor_accept_hours' and (value #>> '{}') ~ '^[0-9]{1,4}$';
  if v_hours is null or v_hours < 12 then
    v_hours := 24;
  end if;

  with waiting as (
    select o.id, o.vendor_id,
      case
        when o.cod then o.created_at
        else (
          select max(p.updated_at)
          from public.order_payment_checkouts(o.id) scope
          join public.payments p on p.checkout_group_id = scope.checkout_group_id
          where p.status = 'success'
        )
      end as since
    from public.orders o
    where o.status = 'placed'
      -- Cheap bound so old unaccepted orders are not rescanned every minute.
      and o.created_at > now() - make_interval(hours => v_hours + 48)
      and (o.cod or public.order_has_collected_money(o.id))
      -- Goods only. Service jobs stay 'placed' until done and tickets need no
      -- accepting: "open the app to accept it" would be wrong for both.
      and exists (
        select 1 from public.order_items i
        where i.order_id = o.id and i.item_kind = 'product'
      )
  ),
  due as (
    select w.id, w.vendor_id, 'new_order' as kind
    from waiting w
    where w.since > now() - interval '6 hours'
    union all
    select w.id, w.vendor_id, 'accept_reminder'
    from waiting w
    where w.since <= now() - make_interval(hours => v_hours) / 2
      and w.since > now() - make_interval(hours => v_hours)
  )
  insert into public.vendor_push_deliveries (order_id, device_token_id, kind)
  select due.id, d.id, due.kind
  from due
  join public.vendors v on v.id = due.vendor_id
  join public.device_tokens d
    on d.vendor_id = due.vendor_id
   and d.user_id = v.owner_user_id
   and d.revoked_at is null
   and d.last_seen_at > now() - interval '14 days'
  where not exists (
    select 1 from public.vendor_push_deliveries x
    where x.order_id = due.id and x.device_token_id = d.id and x.kind = due.kind
  )
  limit greatest(p_limit, 0)
  on conflict (order_id, device_token_id, kind) do nothing;

  get diagnostics v_inserted = row_count;
  return v_inserted;
end;
$$;

revoke all on function public.vendor_order_push_enqueue(int) from public, anon, authenticated;
grant execute on function public.vendor_order_push_enqueue(int) to service_role;
