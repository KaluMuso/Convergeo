-- Lost or damaged parcels (King, 25 Dec 2026): Convergeo pays the shop the item price
-- once the rider has signed for the parcel, up to K1,000 per order during the pilot.
--
-- Switched off: the flag `lost_parcel_payments` is false. A full admin records each
-- payment through the API; nothing is paid by a timer.
--
-- The money is a platform cost: debit the new platform account parcel_loss_expense,
-- credit the shop's vendor_payable. The buyer's refund is separate and untouched.
--
-- Additive only. Reverse (while no payment has been recorded):
--   drop function public.lost_parcel_payment_check(uuid);
--   drop table public.lost_parcel_payments;
--   delete from public.platform_config where key = 'lost_parcel_cap_ngwee';
--   delete from public.feature_flags where flag = 'lost_parcel_payments';
--   delete from public.ledger_accounts where kind = 'parcel_loss_expense';
--   -- then rebuild ledger_accounts_kind_check without parcel_loss_expense.

-- 1. Ledger account. Widen the check from the kinds it allows today, never a fixed list.
do $$
declare
  v_kinds text[];
begin
  select coalesce(array_agg(distinct m[1] order by m[1]), array[]::text[])
  into v_kinds
  from pg_constraint c
  cross join lateral regexp_matches(pg_get_constraintdef(c.oid), '''([^'']+)''', 'g') as m
  where c.conrelid = 'public.ledger_accounts'::regclass
    and c.conname = 'ledger_accounts_kind_check';
  if cardinality(v_kinds) = 0 then
    raise exception 'ledger_accounts_kind_check not found or empty; refusing to rebuild';
  end if;
  if not ('parcel_loss_expense' = any (v_kinds)) then
    v_kinds := v_kinds || 'parcel_loss_expense'::text;
  end if;
  alter table public.ledger_accounts drop constraint ledger_accounts_kind_check;
  execute format(
    'alter table public.ledger_accounts add constraint ledger_accounts_kind_check '
    'check (kind in (%s))',
    (select string_agg(quote_literal(k), ', ' order by k) from unnest(v_kinds) as k)
  );
end;
$$;

insert into public.ledger_accounts (id, kind)
values ('c9000000-0000-0000-0000-000000000009', 'parcel_loss_expense')
on conflict (kind) where vendor_id is null do nothing;

-- 2. Switch (off) and the pilot limit.
insert into public.feature_flags (flag, enabled, description) values
  ('lost_parcel_payments', false,
   'Admins may pay a shop for a parcel lost or damaged after the rider signed for it.')
on conflict (flag) do nothing;

insert into public.platform_config (key, value, description) values
  ('lost_parcel_cap_ngwee', '100000'::jsonb,
   'Most Convergeo pays a shop for one order lost or damaged with the rider (100000 = K1,000).')
on conflict (key) do nothing;

-- 3. One payment per order, ever.
create table public.lost_parcel_payments (
  order_id uuid primary key references public.orders (id) on delete restrict,
  dispatch_id uuid not null references public.dispatch_requests (id) on delete restrict,
  vendor_id uuid not null references public.vendors (id) on delete restrict,
  reason text not null check (reason in ('lost', 'damaged')),
  item_ngwee bigint not null check (item_ngwee > 0),
  cap_ngwee bigint not null check (cap_ngwee > 0),
  paid_ngwee bigint not null check (paid_ngwee > 0),
  note text not null check (char_length(btrim(note)) between 10 and 500),
  recorded_by uuid not null references auth.users (id) on delete restrict,
  recorded_at timestamptz not null default now(),
  constraint lost_parcel_payments_amount_check check (paid_ngwee = least(item_ngwee, cap_ngwee))
);

create index lost_parcel_payments_vendor_idx on public.lost_parcel_payments (vendor_id);
create index lost_parcel_payments_dispatch_idx on public.lost_parcel_payments (dispatch_id);
create index lost_parcel_payments_recorded_by_idx on public.lost_parcel_payments (recorded_by);

alter table public.lost_parcel_payments enable row level security;
alter table public.lost_parcel_payments force row level security;
comment on table public.lost_parcel_payments is
  'Admin-only record of what Convergeo paid a shop for a parcel lost or damaged with the rider. No policies and no grants for anon or authenticated; the API uses the service role.';
revoke all on table public.lost_parcel_payments from public, anon, authenticated;
grant select, insert on table public.lost_parcel_payments to service_role;

-- 4. The rule itself, in one place: the preview reads it, and the payment runs it again
-- under the order lock. `problem` is null only when the payment is allowed.
create function public.lost_parcel_payment_check(p_order uuid)
returns jsonb
language plpgsql
stable
set search_path = ''
as $$
declare
  v_order public.orders%rowtype;
  v_dispatch public.dispatch_requests%rowtype;
  v_item bigint;
  v_cap bigint;
  v_problem text;
begin
  select * into v_order from public.orders where id = p_order;
  if not found then
    return jsonb_build_object('problem', 'order_not_found');
  end if;

  -- The newest delivery attempt decides. If a later attempt never left the shop, the
  -- parcel had come back, whatever an earlier rider signed for.
  select * into v_dispatch
  from public.dispatch_requests d
  where d.order_id = p_order and d.direction = 'delivery'
  order by d.created_at desc, d.id desc
  limit 1;

  -- What the shop is paid on for this order: its lines, less a coupon the shop itself
  -- funds. The same base as escrow/release.py; the delivery fee is never part of it.
  select coalesce(sum(i.qty * i.unit_price_ngwee), 0)
         - case when v_order.coupon_funder = 'vendor'
                then coalesce(v_order.coupon_discount_ngwee, 0) else 0 end
  into v_item
  from public.order_items i where i.order_id = p_order;

  select case when jsonb_typeof(c.value) = 'number' and (c.value #>> '{}') ~ '^[0-9]{1,12}$'
              then (c.value #>> '{}')::bigint end
  into v_cap
  from public.platform_config c where c.key = 'lost_parcel_cap_ngwee';

  v_problem := case
    when not coalesce((select f.enabled from public.feature_flags f
                       where f.flag = 'lost_parcel_payments'), false)
      then 'switched_off'
    when exists (select 1 from public.lost_parcel_payments p where p.order_id = p_order)
      then 'already_paid'
    -- The shop has already been paid for this order, or its cash is on the books.
    when exists (select 1 from public.ledger_transactions t
                 where t.order_id = p_order
                   and t.kind in ('release_to_vendor', 'cod_collected', 'cod_collected_by_vendor'))
      then 'shop_already_paid'
    -- The normal payment to the shop has started and may still finish.
    when exists (select 1 from public.order_money_gates g
                 where g.order_id = p_order and g.gate = 'release')
      then 'shop_already_paid'
    -- A cancelled order never moves again, so the normal payment can't follow this one.
    when v_order.status <> 'cancelled' then 'order_not_cancelled'
    when exists (select 1 from public.order_items i
                 where i.order_id = p_order and i.item_kind <> 'product')
      then 'not_goods'
    -- Still on the road, handed to the buyer, or back at the shop.
    when exists (select 1 from public.dispatch_requests d
                 where d.order_id = p_order
                   and d.status in ('requested', 'accepted', 'picked_up', 'delivered'))
      then 'parcel_not_lost'
    when v_dispatch.id is null or v_dispatch.status <> 'failed'
         or v_dispatch.picked_up_at is null
      then 'rider_never_signed'
    when coalesce(v_cap, 0) <= 0 then 'limit_not_set'
    when v_item <= 0 then 'nothing_to_pay'
  end;

  return jsonb_build_object(
    'problem', v_problem,
    'vendor_id', v_order.vendor_id,
    'dispatch_id', v_dispatch.id,
    'failure_code', v_dispatch.failure_code,
    'failure_reason', v_dispatch.failure_reason,
    'item_ngwee', greatest(v_item, 0),
    'cap_ngwee', v_cap,
    'pay_ngwee', case when v_problem is null then least(v_item, v_cap) end
  );
end;
$$;

revoke all on function public.lost_parcel_payment_check(uuid) from public, anon, authenticated;
grant execute on function public.lost_parcel_payment_check(uuid) to service_role;
