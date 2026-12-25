-- #1810: cumulative open cash-on-delivery cap and a two-strike cash ban.
--
-- Today one account may hold one open cash order (enforce_one_open_cod_order). A second
-- account or a second phone sidesteps it, and a refusal costs the buyer nothing. This adds:
--   1. cod_phone_key(): one canonical key (+260XXXXXXXXX) for a phone written any way.
--   2. cod_strikes: a refusal or no-show marked by an admin. Two active strikes switch cash
--      off for that account AND that phone. Prepaid is never affected.
--   3. record_cod_strike() / reset_cod_strike(): the ONLY way a strike is created or cleared.
--      Both write an audit_log row in the same transaction. A strike needs a cancelled order or
--      a failed delivery. A reset needs a written reason
--      and works once per strike.
--   4. assert_cod_cash_allowed(): called inside the order transaction. Takes advisory locks
--      (account, then each phone key in sorted order), refuses a banned account/phone, and
--      refuses when open cash orders + this checkout exceed the cap across the account AND
--      the phone keys. The cap is platform_config.cod_open_cap_ngwee (default 50000 = K500,
--      delivery included).
--
-- The phone keys of a cash checkout are SAVED on the checkout group at placement
-- (checkout_groups.cod_phone_hashes, salted one-way codes, never the raw number), so a buyer who later changes their profile phone cannot
-- free the cap or move a strike. A cash checkout with no known phone is refused.
--
-- Courier-fault is not a strike kind: record_cod_strike() rejects anything but refusal / no_show.
-- Additive. Reversible (roll the API back first; it calls these functions):
--   delete from public.platform_config where key = 'cod_open_cap_ngwee';
--   drop function if exists public.cod_phone_hash(text);
--   drop table if exists public.cod_private_config;
--   alter table public.checkout_groups drop column if exists cod_phone_hashes;
--   drop function if exists public.assert_cod_cash_allowed(uuid, uuid);
--   drop function if exists public.reset_cod_strike(uuid, uuid, text);
--   drop function if exists public.record_cod_strike(uuid, text, text, uuid);
--   drop function if exists public.cod_strike_keys(uuid, uuid);
--   drop table if exists public.cod_strikes;
--   drop function if exists public.cod_phone_key(text);

alter table public.checkout_groups add column if not exists cod_phone_hashes text[];

comment on column public.checkout_groups.cod_phone_hashes is
  'Salted one-way codes of the checkout phones (account and contact phone), used by the open-cash cap and by strikes. No raw phone number is stored for the cap (erasure policy, King 25 Dec, option A).';

-- Server-only secrets for this feature. NOT platform_config: that table is readable by every
-- signed-in customer, and the salt must not be.
create table if not exists public.cod_private_config (
  key text primary key,
  value text not null
);
alter table public.cod_private_config enable row level security;
alter table public.cod_private_config force row level security;
revoke all on public.cod_private_config from public, anon, authenticated, service_role;
insert into public.cod_private_config (key, value)
values ('phone_hash_salt', gen_random_uuid()::text)
on conflict (key) do nothing;

-- One-way code of a phone key (salted SHA-256). Raises when the salt row is missing.
create or replace function public.cod_phone_hash(p_key text)
returns text
language plpgsql
stable
security definer
set search_path = pg_catalog, public
as $$
declare
  v_salt text;
begin
  select value into v_salt from public.cod_private_config where key = 'phone_hash_salt';
  if v_salt is null then
    raise exception 'FIXA_COD_SALT_MISSING';
  end if;
  return encode(sha256(convert_to(v_salt || ':' || p_key, 'UTF8')), 'hex');
end;
$$;

create or replace function public.cod_phone_key(p_phone text)
returns text
language sql
immutable
set search_path = pg_catalog
as $$
  select case
    when d ~ '^260[79][0-9]{8}$' then '+' || d
    when d ~ '^0[79][0-9]{8}$' then '+260' || substr(d, 2)
    when d ~ '^[79][0-9]{8}$' then '+260' || d
    else null
  end
  from (select regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g') as d) s;
$$;

create table if not exists public.cod_strikes (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null unique references public.orders (id) on delete restrict,
  customer_id uuid not null references auth.users (id) on delete restrict,
  phone_hashes text[] not null default '{}',
  kind text not null check (kind in ('refusal', 'no_show')),
  note text not null check (length(btrim(note)) > 0),
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  reset_at timestamptz,
  reset_by uuid,
  reset_reason text,
  constraint cod_strikes_reset_complete check (
    (reset_at is null and reset_by is null and reset_reason is null)
    or (reset_at is not null and reset_by is not null and length(btrim(reset_reason)) > 0)
  )
);

create index if not exists cod_strikes_customer_active_idx
  on public.cod_strikes (customer_id) where reset_at is null;
create index if not exists cod_strikes_phone_hashes_idx
  on public.cod_strikes using gin (phone_hashes) where reset_at is null;

alter table public.cod_strikes enable row level security;
alter table public.cod_strikes force row level security;
revoke all on public.cod_strikes from public, anon, authenticated;
grant select on public.cod_strikes to service_role;
revoke insert, update, delete, truncate on public.cod_strikes from service_role;

comment on table public.cod_strikes is
  'Admin-marked cash refusals/no-shows (#1810). Two active strikes disable cash for the account and its phones. Written only by record_cod_strike / reset_cod_strike.';

-- Phone keys of one checkout: the account profile phone and the checkout contact phone.
create or replace function public.cod_strike_keys(p_customer uuid, p_group uuid)
returns text[]
language sql
stable
security definer
set search_path = pg_catalog, public
as $$
  select coalesce(
    array(
      select distinct k from (
        select public.cod_phone_key((select phone from public.profiles where id = p_customer)) as k
        union all
        select public.cod_phone_key((select contact_phone from public.checkout_groups where id = p_group))
      ) s where k is not null order by k
    ),
    '{}'::text[]
  );
$$;

create or replace function public.record_cod_strike(
  p_order_id uuid,
  p_kind text,
  p_note text,
  p_actor uuid
) returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_order record;
  v_id uuid;
  v_reset_at timestamptz;
  v_keys text[];
  v_hashes text[];
begin
  if p_kind not in ('refusal', 'no_show') then
    raise exception 'FIXA_COD_STRIKE_KIND: only refusal or no_show count as a strike';
  end if;
  if p_note is null or length(btrim(p_note)) = 0 then
    raise exception 'FIXA_COD_STRIKE_NOTE: a note is required';
  end if;
  if p_actor is null then
    raise exception 'FIXA_COD_STRIKE_ACTOR: actor required';
  end if;
  select id, customer_id, checkout_group_id, cod, status into v_order
    from public.orders where id = p_order_id for update;
  if not found then
    raise exception 'FIXA_COD_STRIKE_ORDER: order not found';
  end if;
  if not v_order.cod then
    raise exception 'FIXA_COD_STRIKE_ORDER: not a cash order';
  end if;
  select id, reset_at into v_id, v_reset_at
    from public.cod_strikes where order_id = p_order_id;
  if found then
    if v_reset_at is not null then
      raise exception 'FIXA_COD_STRIKE_ALREADY_RESET: this order''s strike was cleared';
    end if;
    return v_id; -- replay: one strike per order
  end if;
  -- The order must have failed, never one that was delivered after all. When a courier was
  -- sent, the newest delivery attempt must have failed because the buyer refused or could not
  -- be reached, also after the order is cancelled: a courier or shop fault and a failed return
  -- leg do not count. With no courier on record the admin who confirms the strike decides why
  -- the order was cancelled, and the written note says so.
  if v_order.status in ('delivered', 'completed') or not coalesce((
    select d.status = 'failed'
           and coalesce(d.failure_code, '') in ('customer_refused', 'customer_unavailable')
      from public.dispatch_requests d
     where d.order_id = p_order_id and d.direction = 'delivery'
     order by d.created_at desc, d.id desc
     limit 1
  ), v_order.status = 'cancelled') then
    raise exception 'FIXA_COD_STRIKE_NOT_FAILED: the order is neither cancelled nor a failed delivery';
  end if;
  select coalesce(
           (select g.cod_phone_hashes from public.checkout_groups g
             where g.id = v_order.checkout_group_id),
           array(select public.cod_phone_hash(k) from unnest(
             public.cod_strike_keys(v_order.customer_id, v_order.checkout_group_id)) k))
    into v_hashes;
  insert into public.cod_strikes (order_id, customer_id, phone_hashes, kind, note, created_by)
  values (p_order_id, v_order.customer_id, v_hashes, p_kind, btrim(p_note), p_actor)
  returning id into v_id;
  insert into public.audit_log (actor, action, entity_type, entity_id, before, after, reason)
  values (p_actor, 'admin.cod.strike_recorded', 'cod_strike', v_id, null,
          jsonb_build_object('order_id', p_order_id, 'customer_id', v_order.customer_id,
                             'kind', p_kind, 'phone_codes', coalesce(array_length(v_hashes, 1), 0)),
          btrim(p_note));
  return v_id;
end;
$$;

create or replace function public.reset_cod_strike(
  p_strike_id uuid,
  p_actor uuid,
  p_reason text
) returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_strike record;
begin
  if p_reason is null or length(btrim(p_reason)) = 0 then
    raise exception 'FIXA_COD_STRIKE_REASON: a reason is required to reset a strike';
  end if;
  if p_actor is null then
    raise exception 'FIXA_COD_STRIKE_ACTOR: actor required';
  end if;
  select * into v_strike from public.cod_strikes where id = p_strike_id for update;
  if not found then
    raise exception 'FIXA_COD_STRIKE_MISSING: strike not found';
  end if;
  if v_strike.reset_at is not null then
    raise exception 'FIXA_COD_STRIKE_ALREADY_RESET: strike was already reset';
  end if;
  update public.cod_strikes
     set reset_at = timezone('utc', now()), reset_by = p_actor, reset_reason = btrim(p_reason)
   where id = p_strike_id;
  insert into public.audit_log (actor, action, entity_type, entity_id, before, after, reason)
  values (p_actor, 'admin.cod.strike_reset', 'cod_strike', p_strike_id,
          jsonb_build_object('kind', v_strike.kind, 'order_id', v_strike.order_id,
                             'customer_id', v_strike.customer_id),
          jsonb_build_object('reset', true), btrim(p_reason));
end;
$$;

-- Called inside the order transaction for every cash checkout. Raises a FIXA_ marker the
-- API maps to a customer message. Any other error also aborts the order (fail closed for
-- cash); prepaid checkouts never call this.
create or replace function public.assert_cod_cash_allowed(p_customer uuid, p_group uuid)
returns void
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_keys text[];
  v_hashes text[];
  v_key text;
  v_cap bigint := 50000;
  v_raw jsonb;
  v_strikes integer;
  v_open bigint;
  v_this bigint;
begin
  perform pg_advisory_xact_lock(hashtext('cod_open_order:' || p_customer::text));
  v_keys := public.cod_strike_keys(p_customer, p_group);
  if coalesce(array_length(v_keys, 1), 0) = 0 then
    raise exception 'FIXA_COD_PHONE_REQUIRED';
  end if;
  v_hashes := array(select public.cod_phone_hash(k) from unnest(v_keys) k);
  update public.checkout_groups set cod_phone_hashes = v_hashes where id = p_group;
  for v_key in select unnest(v_keys) order by 1 loop
    perform pg_advisory_xact_lock(hashtext('cod_phone:' || v_key));
  end loop;

  -- One checkout is one decision by the buyer: refusing a parcel from each of two shops that
  -- were ordered together counts once.
  select count(distinct so.checkout_group_id) into v_strikes
    from public.cod_strikes s
    join public.orders so on so.id = s.order_id
   where s.reset_at is null
     and (s.customer_id = p_customer or s.phone_hashes && v_hashes);
  if v_strikes >= 2 then
    raise exception 'FIXA_COD_STRIKES_BLOCKED';
  end if;

  select value into v_raw from public.platform_config where key = 'cod_open_cap_ngwee';
  if v_raw is not null and jsonb_typeof(v_raw) = 'number' and (v_raw #>> '{}') ~ '^[0-9]+$' then
    v_cap := (v_raw #>> '{}')::bigint;
  end if;

  select coalesce(sum(g.total_ngwee), 0) into v_open
    from public.checkout_groups g
   where g.id <> p_group
     and exists (
       select 1 from public.orders o
        where o.checkout_group_id = g.id and o.cod
          and o.status not in ('delivered', 'completed', 'cancelled')
     )
     and (
       g.customer_id = p_customer
       or (g.cod_phone_hashes is not null and g.cod_phone_hashes && v_hashes)
       or (g.cod_phone_hashes is null and (
            public.cod_phone_hash(public.cod_phone_key(g.contact_phone)) = any (v_hashes)
            or public.cod_phone_hash(public.cod_phone_key(
                 (select p.phone from public.profiles p where p.id = g.customer_id)))
                 = any (v_hashes)))
     );
  select total_ngwee into v_this from public.checkout_groups where id = p_group;
  if v_this is null then
    raise exception 'FIXA_COD_CHECK_UNAVAILABLE';
  end if;
  if v_open + v_this > v_cap then
    raise exception 'FIXA_COD_OPEN_CAP';
  end if;
end;
$$;

revoke all on function public.cod_phone_hash(text) from public, anon, authenticated;
grant execute on function public.cod_phone_hash(text) to service_role;
revoke all on function public.cod_phone_key(text) from public;
revoke all on function public.cod_strike_keys(uuid, uuid) from public, anon, authenticated;
revoke all on function public.record_cod_strike(uuid, text, text, uuid) from public, anon, authenticated;
revoke all on function public.reset_cod_strike(uuid, uuid, text) from public, anon, authenticated;
revoke all on function public.assert_cod_cash_allowed(uuid, uuid) from public, anon, authenticated;
grant execute on function public.cod_phone_key(text) to service_role;
grant execute on function public.cod_strike_keys(uuid, uuid) to service_role;
grant execute on function public.record_cod_strike(uuid, text, text, uuid) to service_role;
grant execute on function public.reset_cod_strike(uuid, uuid, text) to service_role;
grant execute on function public.assert_cod_cash_allowed(uuid, uuid) to service_role;

insert into public.platform_config (key, value, description) values
  ('cod_open_cap_ngwee', '50000'::jsonb,
   'Most a buyer (account or phone) may have in open undelivered cash orders in total, delivery included. 50000 = K500.')
on conflict (key) do nothing;

-- Cash checkouts already open at deploy get their codes now, so the cap and strikes see them.
update public.checkout_groups g
   set cod_phone_hashes = array(
         select public.cod_phone_hash(k)
           from unnest(public.cod_strike_keys(g.customer_id, g.id)) k)
 where g.cod_phone_hashes is null
   and exists (
     select 1 from public.orders o
      where o.checkout_group_id = g.id and o.cod
        and o.status not in ('delivered', 'completed', 'cancelled'));
