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
--   fixed               starts_at/ends_at are set by the admin up front.
--   first_live_listing  founding offer: the admin sets only duration_days (60). The window starts
--                       the moment the vendor's FIRST listing goes live (status 'active') and runs
--                       duration_days from then. Until then the row is pending and has no effect.
--                       If the vendor already has a live listing when the row is created, the window
--                       starts at creation. Activation is a DB trigger, so every path that publishes
--                       a listing (vendor app, CSV import, admin) is covered atomically.
--
-- Overlap rule: at most one non-revoked override may cover any instant for a vendor. Enforced
-- here (insert trigger + per-vendor advisory lock), not only in the API.
--
-- Additive only. Down (manual):
--   drop trigger if exists vendor_listings_activate_commission_override on public.vendor_listings;
--   drop function if exists public.vendor_commission_override_activate_on_live();
--   drop trigger if exists vendor_commission_overrides_no_overlap on public.vendor_commission_overrides;
--   drop function if exists public.vendor_commission_overrides_reject_overlap();
--   drop table if exists public.vendor_commission_overrides;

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
  created_at timestamptz not null default timezone('utc', now()),
  revoked_at timestamptz,
  revoked_by uuid,
  check ((starts_at is null) = (ends_at is null)),
  check (ends_at is null or ends_at > starts_at),
  check (anchor <> 'fixed' or starts_at is not null),
  check (anchor <> 'first_live_listing' or duration_days is not null),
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
set search_path = pg_catalog, public
as $$
begin
  if new.revoked_at is not null then
    return new;
  end if;
  perform pg_advisory_xact_lock(hashtextextended(new.vendor_id::text, 7));
  -- Founding row created for a vendor that is already live: the window starts now.
  if tg_op = 'INSERT'
     and new.anchor = 'first_live_listing'
     and new.starts_at is null
     and exists (
       select 1 from public.vendor_listings l
       where l.vendor_id = new.vendor_id and l.status = 'active'
     ) then
    new.starts_at := timezone('utc', now());
    new.ends_at := new.starts_at + make_interval(days => new.duration_days);
  end if;
  if new.starts_at is null then
    return new; -- pending: no effect, nothing to overlap yet
  end if;
  if exists (
    select 1
    from public.vendor_commission_overrides o
    where o.vendor_id = new.vendor_id
      and o.id <> new.id
      and o.revoked_at is null
      and o.starts_at is not null
      and o.starts_at < new.ends_at
      and new.starts_at < o.ends_at
  ) then
    raise exception 'vendor commission override overlaps an existing one'
      using errcode = '23P01';
  end if;
  return new;
end;
$$;

create trigger vendor_commission_overrides_no_overlap
  before insert or update of starts_at, ends_at, revoked_at on public.vendor_commission_overrides
  for each row execute function public.vendor_commission_overrides_reject_overlap();

-- Start the founding window when the vendor's first listing goes live.
create or replace function public.vendor_commission_override_activate_on_live()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  update public.vendor_commission_overrides o
  set starts_at = timezone('utc', now()),
      ends_at = timezone('utc', now()) + make_interval(days => o.duration_days)
  where o.vendor_id = new.vendor_id
    and o.anchor = 'first_live_listing'
    and o.starts_at is null
    and o.revoked_at is null;
  return new;
end;
$$;

revoke all on function public.vendor_commission_override_activate_on_live() from public, anon, authenticated;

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
  'Admin-set per-vendor commission rate (bps) between starts_at and ends_at; wins over the category rate while active. Founding-vendor offer = 0 bps for 60 days.';
