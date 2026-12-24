-- #1811 part 1: buyer delivery PIN. Every NEW delivery order gets a 4-digit PIN that only the
-- buyer can read. A delivery order can only reach `delivered` (which starts the 48h
-- auto-confirm clock) once the PIN is verified, or an admin overrides it with a written reason
-- (audited as order.delivered_without_pin). Orders created before this migration have no PIN
-- row and are NOT gated, so their auto-confirm is unchanged. Additive only.
--
-- Rollback (documented, not run automatically):
--   drop trigger if exists orders_create_delivery_pin on public.orders;
--   drop function if exists public.create_order_delivery_pin(), public.verify_order_delivery_pin(uuid, text, text);
--   drop table if exists public.order_delivery_pins;

create table if not exists public.order_delivery_pins (
  order_id uuid primary key references public.orders (id) on delete cascade,
  pin text not null check (pin ~ '^[0-9]{4}$'),
  failed_attempts integer not null default 0 check (failed_attempts >= 0),
  locked_until timestamptz,
  verified_at timestamptz,
  verified_via text check (verified_via is null or verified_via in ('pin', 'handover_code', 'admin_override')),
  created_at timestamptz not null default timezone('utc', now())
);

comment on table public.order_delivery_pins is
  'Buyer delivery PIN per delivery order (#1811). Service role only: never readable by vendor, admin or client roles. Orders with no row here are legacy and not gated.';

alter table public.order_delivery_pins enable row level security;
alter table public.order_delivery_pins force row level security;
revoke all on table public.order_delivery_pins from anon, authenticated;
grant all on table public.order_delivery_pins to service_role;

create or replace function public.create_order_delivery_pin()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
begin
  if new.fulfilment = 'delivery' then
    insert into public.order_delivery_pins (order_id, pin)
    select new.id,
           lpad((((get_byte(b, 0)::bigint << 24) + (get_byte(b, 1)::bigint << 16)
                  + (get_byte(b, 2)::bigint << 8) + get_byte(b, 3)::bigint) % 10000)::text, 4, '0')
      from (select gen_random_bytes(4) as b) s
    on conflict (order_id) do nothing;
  end if;
  return new;
end;
$$;

drop trigger if exists orders_create_delivery_pin on public.orders;
create trigger orders_create_delivery_pin
  after insert on public.orders
  for each row execute function public.create_order_delivery_pin();

-- Verify a PIN under a row lock. Returns one of:
--   'none'            no PIN on this order (legacy order): caller treats it as not gated
--   'already'         already verified
--   'ok'              matched; marked verified
--   'locked:<secs>'   too many wrong tries; retry after <secs>
--   'invalid:<left>'  wrong PIN; <left> tries remain before the lock
-- 5 wrong tries lock the order's PIN for 15 minutes. A 'handover_code' verification (the
-- courier's 6-digit code matched) is recorded through p_via without a PIN compare.
create or replace function public.verify_order_delivery_pin(
  p_order_id uuid, p_pin text, p_via text default 'pin')
returns text
language plpgsql
security definer
set search_path = public
as $$
declare
  r public.order_delivery_pins%rowtype;
  tries integer;
begin
  select * into r from public.order_delivery_pins where order_id = p_order_id for update;
  if not found then return 'none'; end if;
  if r.verified_at is not null then return 'already'; end if;
  if p_via <> 'handover_code' and r.locked_until is not null and r.locked_until > now() then
    return 'locked:' || ceil(extract(epoch from (r.locked_until - now())))::int;
  end if;
  if p_via = 'handover_code' or r.pin = p_pin then
    update public.order_delivery_pins
       set verified_at = now(), verified_via = p_via, failed_attempts = 0, locked_until = null
     where order_id = p_order_id;
    return 'ok';
  end if;
  tries := r.failed_attempts + 1;
  if tries >= 5 then
    update public.order_delivery_pins
       set failed_attempts = 0, locked_until = now() + interval '15 minutes'
     where order_id = p_order_id;
    return 'locked:900';
  end if;
  update public.order_delivery_pins set failed_attempts = tries where order_id = p_order_id;
  return 'invalid:' || (5 - tries);
end;
$$;

revoke all on function public.verify_order_delivery_pin(uuid, text, text) from public, anon, authenticated;
grant execute on function public.verify_order_delivery_pin(uuid, text, text) to service_role;
revoke all on function public.create_order_delivery_pin() from public, anon, authenticated;
