-- Hand-refund path for returns on cash (pay at the door) orders (#1600).
-- A cash buyer has no Mobile Money number that paid, so the automatic refund
-- payout cannot run. Accepting such a return now parks it in
-- 'awaiting_hand_refund' (no payout, no Lenco call). An admin later records the
-- refund the business sent by hand: amount, reference, who and when.
--
-- The Mobile Money number, reference and admin id of a recorded hand refund live in the
-- admin-only table return_hand_refunds (no policy and no grant for customers, vendors or
-- anon), never on returns, which buyers and shops can read.
--
-- Additive only. Reverse: update returns set status = 'approved' where
-- status = 'awaiting_hand_refund'; drop triggers returns_serialize_payout_reserve and
-- disputes_serialize_order_money and their two functions; drop table
-- return_hand_refunds; drop returns_delivery_once_per_order_uidx and the
-- delivery_refund_order_id column; drop returns_one_live_per_item_uidx; restore
-- returns_status_check to the original four statuses.

alter table public.returns drop constraint if exists returns_status_check;
alter table public.returns
  add constraint returns_status_check
  check (status in ('requested', 'approved', 'rejected', 'completed', 'awaiting_hand_refund'));

-- One live return per order item: the app checks first, but two simultaneous requests
-- (double tap, or lane 1 plus lane 2) would otherwise both insert and both be refunded.
-- Rejected returns do not count, so a buyer can ask again after a rejection.
create unique index if not exists returns_one_live_per_item_uidx
  on public.returns (order_item_id)
  where status in ('requested', 'approved', 'awaiting_hand_refund', 'completed');

-- The delivery fee is refunded once per order. A return that keeps the delivery in its
-- refund claims the order here; a second simultaneous claim hits the unique index and
-- falls back to item-only. Cancelled/rejected returns release the claim.
alter table public.returns
  add column if not exists delivery_refund_order_id uuid references public.orders (id);

create unique index if not exists returns_delivery_once_per_order_uidx
  on public.returns (delivery_refund_order_id)
  where delivery_refund_order_id is not null
    and status in ('awaiting_hand_refund', 'completed');

-- Admin-only record of a hand refund. One row per return (primary key), written in the
-- same database transaction as the ledger posting, the status change and the audit row.
create table if not exists public.return_hand_refunds (
  return_id uuid primary key references public.returns (id),
  order_id uuid not null references public.orders (id),
  amount_ngwee bigint not null check (amount_ngwee > 0),
  reference text not null check (char_length(btrim(reference)) between 1 and 120),
  msisdn text not null check (msisdn ~ '^\+260[0-9]{9}$'),
  refunded_on date not null,
  recorded_by uuid not null references auth.users (id),
  recorded_at timestamptz not null default now()
);

create index if not exists return_hand_refunds_order_idx
  on public.return_hand_refunds (order_id);

alter table public.return_hand_refunds enable row level security;
alter table public.return_hand_refunds force row level security;
comment on table public.return_hand_refunds is
  'Admin-only: Mobile Money number, reference and admin of a hand refund. No policies and no grants for anon or authenticated; the API reads and writes it with the service role.';
revoke all on table public.return_hand_refunds from public, anon, authenticated;
grant select, insert on table public.return_hand_refunds to service_role;

-- Opening a return changes what a payout may take (earnings of an order with an open
-- return are held). Payout reservation computes that under the per-vendor advisory lock
-- below, so a return insert takes the same lock: the two are serialized and a payout can
-- no longer be reserved from a snapshot that predates a return opening at the same moment.
create or replace function public.returns_serialize_with_payout_reserve()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_vendor uuid;
begin
  select o.vendor_id into v_vendor
  from public.order_items oi
  join public.orders o on o.id = oi.order_id
  where oi.id = new.order_item_id;
  if v_vendor is not null then
    perform pg_advisory_xact_lock(hashtext('vendor_payout_reserve:' || v_vendor::text));
  end if;
  return new;
end;
$$;

revoke all on function public.returns_serialize_with_payout_reserve() from public, anon, authenticated;

drop trigger if exists returns_serialize_payout_reserve on public.returns;
create trigger returns_serialize_payout_reserve
  before insert on public.returns
  for each row execute function public.returns_serialize_with_payout_reserve();

-- Confirming the cash of an order releases the shop's earnings. An open dispute holds that
-- release, so the check and the release run under the per-order escrow lock; a dispute
-- insert takes the same lock, so it can no longer slip in between the check and the release.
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
