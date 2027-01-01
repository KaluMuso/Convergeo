-- Points for a cash order wait until the cash is recorded (#1252).
--
-- private.points_award_order already waits for the shop release on prepaid
-- orders but skipped the same step for cash orders. A cash order now needs its
-- `cod-collect-<order>` ledger transaction first; until then the answer is
-- 'not_yet' and the next sweep looks again. Nothing else in the function changes.
--
-- private.points_sweep takes the oldest 2,000 orders per run. Waiting orders would fill
-- those places, so it now skips orders that can't earn yet for a lasting reason before it
-- counts to 2,000, and still finds an order whose cash is recorded late.
--
-- Additive and inert: `loyalty_points` is off, so no points are earned today.
-- Reversible: re-run both function bodies from 20261117010100_loyalty_points.sql.

create or replace function private.points_award_order(
  p_order uuid,
  p_now timestamptz default timezone('utc', now())
)
returns text
language plpgsql
security definer
set search_path = public, private
as $$
declare
  v_order record;
  v_owner uuid;
  v_delivered_at timestamptz;
  v_window_hours integer;
  v_paid bigint;
  v_refunded bigint;
  v_points bigint;
  v_day_left bigint;
  v_key text := 'earn-ord-' || p_order::text;
begin
  if not coalesce((select enabled from public.feature_flags where flag = 'loyalty_points'), false) then
    return 'flag_off';
  end if;
  if exists (select 1 from public.points_ledger where idempotency_key = v_key) then
    return 'already_awarded';
  end if;

  select id, customer_id, vendor_id, status, cod into v_order
  from public.orders where id = p_order;
  if not found then
    return 'not_eligible:order_not_found';
  end if;
  if v_order.status not in ('delivered', 'completed') then
    return 'not_eligible:status_' || v_order.status;
  end if;

  select owner_user_id into v_owner from public.vendors where id = v_order.vendor_id;
  if v_owner = v_order.customer_id then
    return 'not_eligible:self_order';
  end if;
  -- TODO-after-#792: also refuse a gift order whose recipient is the buyer.

  select max(created_at) into v_delivered_at
  from public.order_events
  where order_id = p_order and to_status in ('delivered', 'completed');
  if v_delivered_at is null then
    return 'not_eligible:no_delivery_event';
  end if;

  select coalesce(
           max(greatest(48, least(168, vl.return_window_hours))) filter (
             where vl.returnable and vl.return_window_hours is not null
           ),
           private.points_cfg('points_return_window_default_hours', 48)::integer
         )
    into v_window_hours
  from public.order_items oi
  left join public.order_item_products oip on oip.order_item_id = oi.id
  left join public.vendor_listings vl on vl.id = oip.listing_id
  where oi.order_id = p_order;

  if p_now < v_delivered_at + make_interval(hours => v_window_hours) then
    return 'not_yet';
  end if;

  if not v_order.cod and v_order.status <> 'completed' and not exists (
    select 1 from public.ledger_transactions
    where order_id = p_order and kind = 'release_to_vendor'
  ) then
    return 'not_yet';
  end if;

  -- A cash order earns only once its cash is in the ledger. Every way of booking
  -- it (rider, shop, Mobile Money at the door) posts under this one key, and a
  -- 'completed' status alone is not proof (see payments/cod.py).
  if v_order.cod and not exists (
    select 1 from public.ledger_transactions
    where idempotency_key = 'cod-collect-' || p_order::text
      and order_id = p_order
  ) then
    return 'not_yet';
  end if;

  if exists (
    select 1 from public.disputes
    where order_id = p_order and status in ('open', 'vendor_responded')
  ) then
    return 'not_yet';
  end if;
  if exists (
    select 1 from public.returns r
    join public.order_items oi on oi.id = r.order_item_id
    where oi.order_id = p_order and r.status in ('requested', 'approved')
  ) then
    return 'not_yet';
  end if;

  select coalesce(sum(qty::bigint * unit_price_ngwee), 0) into v_paid
  from public.order_items where order_id = p_order;
  select coalesce(sum(amount_ngwee), 0) into v_refunded
  from public.refunds where order_id = p_order and status = 'completed';

  -- Serialise per user so the day cap holds under concurrent sweeps.
  perform pg_advisory_xact_lock(hashtextextended('points:' || v_order.customer_id::text, 0));
  if exists (select 1 from public.points_ledger where idempotency_key = v_key) then
    return 'already_awarded';
  end if;

  v_points := greatest(v_paid - v_refunded, 0)
              / greatest(private.points_cfg('points_earn_ngwee_per_point', 100), 1);
  v_points := least(v_points, private.points_cfg('points_cap_per_order', 2000));
  v_day_left := greatest(
    private.points_cfg('points_cap_per_day', 5000)
      - private.points_day_earned(v_order.customer_id, p_now),
    0
  );
  v_points := least(v_points, v_day_left);

  perform private.points_insert(
    v_order.customer_id, v_points::integer, 'order_completed', v_key,
    p_order, null, null,
    case when v_points = 0 then 'capped_or_zero' end, p_now
  );
  return case when v_points = 0 then 'capped' else 'awarded' end;
end;
$$;

-- Same grants as before (create or replace keeps them; stated so a replay on a
-- fresh database cannot differ).
revoke all on function private.points_award_order(uuid, timestamptz)
  from public, anon, authenticated;
grant execute on function private.points_award_order(uuid, timestamptz) to service_role;

-- The tick: earn for orders past their window, re-check reversals, expire.
create or replace function private.points_sweep(
  p_now timestamptz default timezone('utc', now())
)
returns jsonb
language plpgsql
security definer
set search_path = public, private
as $$
declare
  v_order uuid;
  v_outcome text;
  v_awarded integer := 0;
  v_reversed integer := 0;
  v_expired integer := 0;
begin
  -- Reversals first and regardless of the flag: refunds must always claw back.
  for v_order in
    select distinct pl.order_id
    from public.points_ledger pl
    join public.refunds rf on rf.order_id = pl.order_id and rf.status = 'completed'
    where pl.reason = 'order_completed' and pl.points > 0
  loop
    if private.points_reverse_order(v_order) > 0 then
      v_reversed := v_reversed + 1;
    end if;
  end loop;

  if not coalesce((select enabled from public.feature_flags where flag = 'loyalty_points'), false) then
    return jsonb_build_object('enabled', false, 'awarded', 0, 'reversed', v_reversed, 'expired', 0);
  end if;

  for v_order in
    select o.id
    from public.orders o
    left join public.ledger_transactions cash
      on cash.idempotency_key = 'cod-collect-' || o.id::text
      and cash.order_id = o.id
    where o.status in ('delivered', 'completed')
      -- Cash may be recorded long after the last change to the order.
      and (
        o.updated_at > p_now - interval '60 days'
        or cash.created_at > p_now - interval '60 days'
      )
      and not exists (
        select 1 from public.points_ledger pl
        where pl.idempotency_key = 'earn-ord-' || o.id::text
      )
      -- Orders that can wait for weeks, or for ever, must not fill the batch: cash that
      -- is not recorded, a prepaid order not released to the shop, a shop's own order, an
      -- order that was never handed over (a free event booking starts as completed).
      -- points_award_order checks each of these again.
      and (not o.cod or cash.id is not null)
      and (o.cod or o.status = 'completed' or exists (
        select 1 from public.ledger_transactions rel
        where rel.order_id = o.id and rel.kind = 'release_to_vendor'
      ))
      and not exists (
        select 1 from public.vendors v
        where v.id = o.vendor_id and v.owner_user_id = o.customer_id
      )
      and exists (
        select 1 from public.order_events ev
        where ev.order_id = o.id and ev.to_status in ('delivered', 'completed')
      )
    -- The id gives two sweeps at once the same order, so they rarely wait on each other.
    order by o.updated_at, o.id
    limit 2000
  loop
    v_outcome := private.points_award_order(v_order, p_now);
    if v_outcome = 'awarded' then
      v_awarded := v_awarded + 1;
    end if;
  end loop;

  v_expired := private.points_expire_inactive(p_now);
  return jsonb_build_object(
    'enabled', true, 'awarded', v_awarded, 'reversed', v_reversed, 'expired', v_expired
  );
end;
$$;

revoke all on function private.points_sweep(timestamptz) from public, anon, authenticated;
grant execute on function private.points_sweep(timestamptz) to service_role;
