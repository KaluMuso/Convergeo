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
-- Overlap rule: at most one non-revoked override may cover any instant for a vendor. Enforced
-- here (insert trigger + per-vendor advisory lock), not only in the API.
--
-- Additive only. Down (manual):
--   drop trigger if exists vendor_commission_overrides_no_overlap on public.vendor_commission_overrides;
--   drop function if exists public.vendor_commission_overrides_reject_overlap();
--   drop table if exists public.vendor_commission_overrides;

create table public.vendor_commission_overrides (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete restrict,
  rate_bps integer not null default 0 check (rate_bps between 0 and 2000),
  starts_at timestamptz not null default timezone('utc', now()),
  ends_at timestamptz not null,
  reason text not null check (char_length(btrim(reason)) between 1 and 500),
  created_by uuid not null,
  created_at timestamptz not null default timezone('utc', now()),
  revoked_at timestamptz,
  revoked_by uuid,
  check (ends_at > starts_at),
  check ((revoked_at is null) = (revoked_by is null))
);

create index vendor_commission_overrides_vendor_idx
  on public.vendor_commission_overrides (vendor_id, ends_at desc);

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
  if exists (
    select 1
    from public.vendor_commission_overrides o
    where o.vendor_id = new.vendor_id
      and o.id <> new.id
      and o.revoked_at is null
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
  before insert on public.vendor_commission_overrides
  for each row execute function public.vendor_commission_overrides_reject_overlap();

alter table public.vendor_commission_overrides enable row level security;
alter table public.vendor_commission_overrides force row level security;
revoke all on public.vendor_commission_overrides from public, anon, authenticated;
grant select, insert, update on public.vendor_commission_overrides to service_role;

comment on table public.vendor_commission_overrides is
  'Admin-set per-vendor commission rate (bps) between starts_at and ends_at; wins over the category rate while active. Founding-vendor offer = 0 bps for 60 days.';
