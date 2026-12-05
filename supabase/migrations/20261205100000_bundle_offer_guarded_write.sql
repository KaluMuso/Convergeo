-- Bundle booking guard follow-ups (#1108, from the #1105 review).
--
-- 1. public.offer_open_service_bookings(offer): the open (unconsumed, non-cancelled,
--    checkout not expired / abandoned) service deposits of a bundle, filtered IN SQL.
--    The API used to read every order_items row of the offer through PostgREST, which
--    caps rows (default 1000), so a busy bundle could hide a booking from the guard.
-- 2. public.offer_guarded_write(...): locks the offer row, re-checks the bookings and
--    writes the change (header + optional item set) in ONE transaction. A booking
--    placement locks the same offer row FOR UPDATE (rfq/engagement.py), so a booking
--    can no longer slip in between the guard check and the vendor/admin write.
-- 3. public.stranded_bundle_service_bookings(): bundles that are no longer live
--    (ended, archived, paused) but still hold an open booking, for ops alerts. A
--    window that simply runs out cannot be blocked at write time.
--
-- Order statuses (orders_status_check): placed, confirmed, processing, ready, shipped,
-- delivered, completed, cancelled. `cancelled` is the only status that frees a
-- booking; `completed` + never consumed is reported separately (order_status column)
-- so the admin screen can show it, and the admin override still applies.
--
-- Additive. Reversible:
--   drop function if exists public.stranded_bundle_service_bookings();
--   drop function if exists public.offer_guarded_write(uuid, uuid, jsonb, jsonb, boolean);
--   drop function if exists public.offer_open_service_bookings(uuid);

create or replace function public.offer_open_service_bookings(p_offer_id uuid)
returns table (order_item_id uuid, order_id uuid, order_status text, paid boolean)
language sql
stable
set search_path = pg_catalog, public
as $$
  select oi.id, ord.id, ord.status, coalesce(cg.status, '') = 'completed'
  from public.order_items oi
  join public.orders ord on ord.id = oi.order_id
  left join public.checkout_groups cg on cg.id = ord.checkout_group_id
  where oi.offer_id = p_offer_id
    and oi.item_kind = 'service_deposit'
    and ord.status <> 'cancelled'
    and coalesce(cg.status, '') not in ('expired', 'abandoned')
    and oi.offer_snapshot ->> 'kind' = 'service'
    and coalesce((oi.offer_snapshot ->> 'line_list_total_ngwee')::bigint, 0) > 0
    and coalesce((oi.offer_snapshot ->> 'line_final_total_ngwee')::bigint, 0) > 0
    and not exists (
      select 1
      from public.order_items used
      join public.orders used_ord on used_ord.id = used.order_id
      left join public.checkout_groups used_cg on used_cg.id = used_ord.checkout_group_id
      where used.offer_snapshot ->> 'service_order_item_id' = oi.id::text
        and used.item_kind <> 'service_deposit'
        and used_ord.status <> 'cancelled'
        and coalesce(used_cg.status, '') not in ('expired', 'abandoned')
    );
$$;

create or replace function public.offer_guarded_write(
  p_offer_id uuid,
  p_vendor_id uuid,
  p_patch jsonb,
  p_items jsonb,
  p_enforce boolean
)
returns integer
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  v_type text;
  v_reserved integer;
  v_open integer := 0;
  v_key text;
begin
  -- Only these columns may be written; anything else is a caller bug, not a no-op.
  for v_key in select jsonb_object_keys(coalesce(p_patch, '{}'::jsonb)) loop
    if v_key not in (
      'title', 'status', 'starts_at', 'ends_at', 'buy_qty', 'get_qty', 'bundle_pricing',
      'addon_percent_off', 'bundle_price_ngwee', 'buy_n', 'pay_m', 'gift_stock_total',
      'max_applications_per_order', 'per_customer_limit', 'paused_by_admin', 'admin_note',
      'updated_by'
    ) then
      raise exception 'OFFER_PATCH_UNKNOWN_KEY:%', v_key;
    end if;
  end loop;

  select o.offer_type, o.gift_stock_reserved into v_type, v_reserved
  from public.offers o
  where o.id = p_offer_id
    and (p_vendor_id is null or o.vendor_id = p_vendor_id)
  for update;
  if not found then
    raise exception 'OFFER_NOT_FOUND';
  end if;

  -- Checked on the locked row: a concurrent reservation cannot slip under the new total.
  if nullif(p_patch ->> 'gift_stock_total', '') is not null
     and (p_patch ->> 'gift_stock_total')::integer < v_reserved then
    raise exception 'OFFER_GIFT_STOCK_BELOW_RESERVED';
  end if;

  if v_type = 'bundle' then
    select count(*)::integer into v_open from public.offer_open_service_bookings(p_offer_id);
    if p_enforce and v_open > 0 then
      raise exception 'OFFER_OPEN_SERVICE_BOOKINGS';
    end if;
  end if;

  -- Whitelisted columns only; a key that is absent keeps the stored value, a JSON
  -- null clears it. offer_type is immutable and never written here.
  update public.offers o set
    title = case when p_patch ? 'title' then p_patch ->> 'title' else o.title end,
    status = case when p_patch ? 'status' then p_patch ->> 'status' else o.status end,
    starts_at = case when p_patch ? 'starts_at'
      then (p_patch ->> 'starts_at')::timestamptz else o.starts_at end,
    ends_at = case when p_patch ? 'ends_at'
      then (p_patch ->> 'ends_at')::timestamptz else o.ends_at end,
    buy_qty = case when p_patch ? 'buy_qty'
      then (p_patch ->> 'buy_qty')::integer else o.buy_qty end,
    get_qty = case when p_patch ? 'get_qty'
      then (p_patch ->> 'get_qty')::integer else o.get_qty end,
    bundle_pricing = case when p_patch ? 'bundle_pricing'
      then p_patch ->> 'bundle_pricing' else o.bundle_pricing end,
    addon_percent_off = case when p_patch ? 'addon_percent_off'
      then (p_patch ->> 'addon_percent_off')::integer else o.addon_percent_off end,
    bundle_price_ngwee = case when p_patch ? 'bundle_price_ngwee'
      then (p_patch ->> 'bundle_price_ngwee')::bigint else o.bundle_price_ngwee end,
    buy_n = case when p_patch ? 'buy_n' then (p_patch ->> 'buy_n')::integer else o.buy_n end,
    pay_m = case when p_patch ? 'pay_m' then (p_patch ->> 'pay_m')::integer else o.pay_m end,
    gift_stock_total = case when p_patch ? 'gift_stock_total'
      then (p_patch ->> 'gift_stock_total')::integer else o.gift_stock_total end,
    max_applications_per_order = case when p_patch ? 'max_applications_per_order'
      then (p_patch ->> 'max_applications_per_order')::integer
      else o.max_applications_per_order end,
    per_customer_limit = case when p_patch ? 'per_customer_limit'
      then (p_patch ->> 'per_customer_limit')::integer else o.per_customer_limit end,
    paused_by_admin = case when p_patch ? 'paused_by_admin'
      then (p_patch ->> 'paused_by_admin')::boolean else o.paused_by_admin end,
    admin_note = case when p_patch ? 'admin_note'
      then p_patch ->> 'admin_note' else o.admin_note end,
    updated_by = case when p_patch ? 'updated_by'
      then (p_patch ->> 'updated_by')::uuid else o.updated_by end
  where o.id = p_offer_id;

  if p_items is not null then
    delete from public.offer_items where offer_id = p_offer_id;
    insert into public.offer_items
      (offer_id, role, item_kind, listing_id, service_id, event_id, qty, sort_order)
    select p_offer_id, r.role, r.item_kind, r.listing_id, r.service_id, r.event_id,
           coalesce(r.qty, 1), coalesce(r.sort_order, 0)
    from jsonb_to_recordset(p_items) as r(
      role text, item_kind text, listing_id uuid, service_id uuid, event_id uuid,
      qty integer, sort_order integer
    );
  end if;

  return v_open;
end;
$$;

create or replace function public.stranded_bundle_service_bookings()
returns table (offer_id uuid, vendor_id uuid, reason text, open_bookings integer)
language sql
stable
set search_path = pg_catalog, public
as $$
  select o.id, o.vendor_id,
         case
           when o.status = 'archived' then 'archived'
           when o.ends_at is not null and o.ends_at <= timezone('utc', now()) then 'ended'
           when o.status <> 'active' then 'not_active'
           else 'paused_by_admin'
         end,
         b.n
  from public.offers o
  cross join lateral (
    select count(*)::integer as n from public.offer_open_service_bookings(o.id)
  ) b
  where o.offer_type = 'bundle'
    and b.n > 0
    and (
      o.status <> 'active'
      or o.paused_by_admin
      or (o.ends_at is not null and o.ends_at <= timezone('utc', now()))
    );
$$;

revoke all on function public.offer_open_service_bookings(uuid) from public, anon, authenticated;
revoke all on function public.offer_guarded_write(uuid, uuid, jsonb, jsonb, boolean)
  from public, anon, authenticated;
revoke all on function public.stranded_bundle_service_bookings()
  from public, anon, authenticated;
grant execute on function public.offer_open_service_bookings(uuid) to service_role;
grant execute on function public.offer_guarded_write(uuid, uuid, jsonb, jsonb, boolean)
  to service_role;
grant execute on function public.stranded_bundle_service_bookings() to service_role;
