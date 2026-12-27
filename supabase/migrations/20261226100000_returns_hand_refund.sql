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
-- Additive only. Reverse: update returns set status = 'rejected' where
-- status = 'awaiting_hand_refund' (never 'approved': an approved cash return would be
-- refunded automatically, which a cash buyer cannot receive); drop trigger returns_serialize_payout_reserve and its
-- function; drop table
-- return_hand_refunds; drop returns_delivery_once_per_order_uidx and the
-- delivery_refund_order_id column; drop returns_one_live_per_item_uidx; restore
-- returns_status_check to the original four statuses.

alter table public.returns drop constraint if exists returns_status_check;
alter table public.returns
  add constraint returns_status_check
  check (status in ('requested', 'approved', 'rejected', 'completed', 'awaiting_hand_refund'));

-- Preflight for the unique index below. An earlier version let a lane 2 request be filed
-- twice, or left a 'requested' row behind when its refund failed. A duplicate that is still
-- only 'requested' AND has no refund behind it never moved money, so it is closed as
-- 'rejected' (a row with a refund, or an older/further-along sibling, is kept). A row with
-- money behind it is never closed here. If an item still has two live returns after that,
-- money may have moved twice: stop here, loudly, and let an admin decide, rather than guess.
update public.returns r
set status = 'rejected', updated_at = timezone('utc', now())
where r.status = 'requested'
  and not exists (
    select 1 from public.refunds f
    where f.source_key like 'return-' || r.id::text || '%'
      and f.status in ('pending', 'processing', 'awaiting_payout', 'needs_destination',
                       'manual_review', 'completed')
  )
  and exists (
    select 1 from public.returns k
    where k.order_item_id = r.order_item_id
      and k.id <> r.id
      and k.status in ('requested', 'approved', 'awaiting_hand_refund', 'completed')
      and (
        k.status <> 'requested'
        or exists (
          select 1 from public.refunds kf
          where kf.source_key like 'return-' || k.id::text || '%'
            and kf.status in ('pending', 'processing', 'awaiting_payout', 'needs_destination',
                              'manual_review', 'completed'))
        or k.created_at < r.created_at
        or (k.created_at = r.created_at and k.id < r.id)
      )
  );

do $$
declare
  dup text;
begin
  select string_agg(order_item_id::text, ', ') into dup
  from (
    select order_item_id from public.returns
    where status in ('requested', 'approved', 'awaiting_hand_refund', 'completed')
    group by order_item_id having count(*) > 1
  ) d;
  if dup is not null then
    raise exception 'returns_one_live_per_item: order items with more than one live return: %', dup;
  end if;
end
$$;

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

-- One Mobile Money transfer pays one return. The reference is the only thing that ties a
-- record to the transfer that really left the business, and the recorded amount is the
-- transfer's whole amount, so a reference may appear once: what is recorded can then never
-- add up to more than what was sent, also when two admins record at the same moment.
-- Compared without case, spaces or punctuation, so "MP 1234.A" and "mp1234a" are the same.
alter table public.return_hand_refunds
  drop constraint if exists return_hand_refunds_reference_readable;
alter table public.return_hand_refunds
  add constraint return_hand_refunds_reference_readable check (reference ~ '[A-Za-z0-9]');

create unique index if not exists return_hand_refunds_one_transfer_uidx
  on public.return_hand_refunds
  (upper(regexp_replace(reference, '[^A-Za-z0-9]', '', 'g')));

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
