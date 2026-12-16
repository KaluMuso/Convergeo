-- Founding-vendor offer: per-vendor commission override with an end date.
--
-- An admin-set row replaces the normal category commission rate for ONE vendor between
-- starts_at and ends_at (the founding offer is rate_bps = 0 for 60 days). When no active
-- row exists the normal D4 category rate applies. Orders snapshot the rate they were
-- priced at (orders.commission_snapshot), so a later expiry/revoke never changes an order
-- that is already placed.
--
-- Access: service-role only (the admin API checks the role and writes the audit_log row).
-- RLS is enabled and forced with no client grant, so customers/vendors cannot read or write.
--
-- Two anchors:
--   fixed               starts_at/ends_at are set by the admin up front (max 366 days).
--   first_live_listing  founding offer: the admin sets only duration_days (60). The window starts
--                       the moment the vendor's FIRST listing goes live (status 'active') and runs
--                       duration_days from then. Until then the row is pending and has no effect.
--                       If the vendor already has a live listing when the row is created, the window
--                       starts at creation. Activation is a DB trigger, so every path that publishes
--                       a listing (vendor app, CSV import, admin) is covered atomically.
--
-- Invariants (all enforced here, not only in the API):
--   * a vendor has at most one non-revoked founding row (unique index);
--   * dated windows of one vendor never overlap; a fixed window can never be added while a
--     pending founding row exists, and a founding row can never be added while another window
--     is still running or upcoming. That is what makes activation (pending -> started) safe:
--     it cannot collide with anything, so publishing a listing can never fail on this table;
--   * at most platform_config.founding_vendor_cap (default 20, never read below 1) non-revoked founding rows exist,
--     counted under a global advisory lock so concurrent creates cannot exceed it;
--   * rows are immutable except: pending -> started (by activation) and revoke (once).
--
-- Additive only. Down (manual):
--   drop trigger if exists vendor_listings_activate_commission_override on public.vendor_listings;
--   drop function if exists public.vendor_commission_override_activate_on_live();
--   drop trigger if exists vendor_commission_overrides_immutable on public.vendor_commission_overrides;
--   drop trigger if exists vendor_commission_overrides_no_overlap on public.vendor_commission_overrides;
--   drop function if exists public.vendor_commission_overrides_guard_immutable();
--   drop function if exists public.vendor_commission_overrides_reject_overlap();
--   drop table if exists public.vendor_commission_overrides;
--   delete from public.platform_config where key = 'founding_vendor_cap';

insert into public.platform_config (key, value, description)
values (
  'founding_vendor_cap',
  '20'::jsonb,
  'Max vendors that can hold a (non-revoked) founding-vendor commission override.'
)
on conflict (key) do nothing;

create table public.vendor_commission_overrides (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete restrict,
  rate_bps integer not null default 0 check (rate_bps between 0 and 2000),
  anchor text not null default 'fixed' check (anchor in ('fixed', 'first_live_listing')),
  duration_days integer check (duration_days between 1 and 365),
  starts_at timestamptz,
  ends_at timestamptz,
  reason text not null check (char_length(btrim(reason)) between 1 and 500),
  created_by uuid not null,
  created_at timestamptz not null default now(),
  revoked_at timestamptz,
  revoked_by uuid,
  check ((starts_at is null) = (ends_at is null)),
  check (ends_at is null or ends_at > starts_at),
  check (anchor <> 'fixed' or starts_at is not null),
  check (anchor <> 'first_live_listing' or duration_days is not null),
  check (anchor <> 'fixed' or ends_at <= starts_at + interval '366 days'),
  check ((revoked_at is null) = (revoked_by is null))
);

create index vendor_commission_overrides_vendor_idx
  on public.vendor_commission_overrides (vendor_id, ends_at desc);

-- One live-or-pending founding row per vendor.
create unique index vendor_commission_overrides_one_first_live
  on public.vendor_commission_overrides (vendor_id)
  where anchor = 'first_live_listing' and revoked_at is null;

create or replace function public.vendor_commission_overrides_reject_overlap()
returns trigger
language plpgsql
set search_path = ''
as $$
declare
  v_cap integer;
  v_count integer;
begin
  if new.revoked_at is not null then
    return new;
  end if;
  -- Activation (pending -> started) is exempt: the invariants below guarantee it cannot collide.
  if tg_op = 'UPDATE' and old.starts_at is null and new.starts_at is not null then
    return new;
  end if;

  if new.anchor = 'first_live_listing' and tg_op = 'INSERT' then
    -- Global lock first (fixed order: global, then vendor) so the cap cannot be raced.
    perform pg_advisory_xact_lock(hashtextextended('vendor_commission_founding_cap', 11));
    -- Clamped: a missing, non-numeric or <= 0 setting can never block every founding grant.
    select greatest(1, coalesce((
      select case when p.value #>> '{}' ~ '^-?[0-9]{1,6}$' then (p.value #>> '{}')::integer end
      from public.platform_config p
      where p.key = 'founding_vendor_cap'), 20))
      into v_cap;
    select count(*) into v_count
    from public.vendor_commission_overrides o
    where o.anchor = 'first_live_listing' and o.revoked_at is null;
    if v_count >= v_cap then
      raise exception 'founding vendor cap reached (%)', v_cap using errcode = '23514';
    end if;
  end if;

  perform pg_advisory_xact_lock(hashtextextended(new.vendor_id::text, 7));

  -- Founding row for a vendor that is already live: the window starts when the row is created.
  if tg_op = 'INSERT'
     and new.anchor = 'first_live_listing'
     and new.starts_at is null
     and exists (
       select 1 from public.vendor_listings l
       where l.vendor_id = new.vendor_id and l.status = 'active'
     ) then
    new.starts_at := now();
    new.ends_at := new.starts_at + make_interval(days => new.duration_days);
  end if;

  if new.starts_at is null then
    -- Pending founding row: nothing else may be running or upcoming for this vendor.
    if exists (
      select 1 from public.vendor_commission_overrides o
      where o.vendor_id = new.vendor_id and o.id <> new.id and o.revoked_at is null
        and (o.ends_at is null or o.ends_at > now())
    ) then
      raise exception 'vendor commission override overlaps an existing one' using errcode = '23P01';
    end if;
    return new;
  end if;

  -- Dated window: no pending founding row and no overlapping dated window.
  if exists (
    select 1 from public.vendor_commission_overrides o
    where o.vendor_id = new.vendor_id and o.id <> new.id and o.revoked_at is null
      and (
        o.starts_at is null
        or (o.starts_at < new.ends_at and new.starts_at < o.ends_at)
      )
  ) then
    raise exception 'vendor commission override overlaps an existing one' using errcode = '23P01';
  end if;
  return new;
end;
$$;

create trigger vendor_commission_overrides_no_overlap
  before insert or update of starts_at, ends_at, revoked_at on public.vendor_commission_overrides
  for each row execute function public.vendor_commission_overrides_reject_overlap();

-- Rows are immutable except pending -> started and a single revoke.
create or replace function public.vendor_commission_overrides_guard_immutable()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if old.revoked_at is not null then
    raise exception 'a revoked commission override cannot be changed' using errcode = '23514';
  end if;
  if new.vendor_id is distinct from old.vendor_id
     or new.rate_bps is distinct from old.rate_bps
     or new.anchor is distinct from old.anchor
     or new.duration_days is distinct from old.duration_days
     or new.reason is distinct from old.reason
     or new.created_by is distinct from old.created_by
     or new.created_at is distinct from old.created_at
     or new.id is distinct from old.id then
    raise exception 'commission override vendor, rate, reason and duration are immutable'
      using errcode = '23514';
  end if;
  if new.starts_at is distinct from old.starts_at or new.ends_at is distinct from old.ends_at then
    if not (
      old.starts_at is null
      and old.anchor = 'first_live_listing'
      and new.starts_at is not null
      and new.ends_at = new.starts_at + make_interval(days => old.duration_days)
    ) then
      raise exception 'commission override dates are immutable' using errcode = '23514';
    end if;
  end if;
  return new;
end;
$$;

create trigger vendor_commission_overrides_immutable
  before update on public.vendor_commission_overrides
  for each row execute function public.vendor_commission_overrides_guard_immutable();

-- Start the founding window when the vendor's first listing goes live.
create or replace function public.vendor_commission_override_activate_on_live()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.vendor_commission_overrides o
  set starts_at = now(),
      ends_at = now() + make_interval(days => o.duration_days)
  where o.vendor_id = new.vendor_id
    and o.anchor = 'first_live_listing'
    and o.starts_at is null
    and o.revoked_at is null;
  return new;
end;
$$;

revoke all on function public.vendor_commission_overrides_reject_overlap()
  from public, anon, authenticated;
revoke all on function public.vendor_commission_overrides_guard_immutable()
  from public, anon, authenticated;
revoke all on function public.vendor_commission_override_activate_on_live()
  from public, anon, authenticated;

create trigger vendor_listings_activate_commission_override
  after insert or update of status on public.vendor_listings
  for each row
  when (new.status = 'active')
  execute function public.vendor_commission_override_activate_on_live();

alter table public.vendor_commission_overrides enable row level security;
alter table public.vendor_commission_overrides force row level security;
revoke all on public.vendor_commission_overrides from public, anon, authenticated;
grant select, insert, update on public.vendor_commission_overrides to service_role;

comment on table public.vendor_commission_overrides is
  'Admin-set per-vendor commission rate (bps) between starts_at and ends_at; wins over the category rate while active. Founding-vendor offer = 0 bps for 60 days from the first live listing, capped by platform_config.founding_vendor_cap.';
