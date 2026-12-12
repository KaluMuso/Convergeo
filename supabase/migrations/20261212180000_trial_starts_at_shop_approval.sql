-- Trial clock starts when the shop is approved, not at sign-up (King, 11 Dec 2026).
--
-- Before: vendor_businesses.trial_ends_at = created_at + 1 month (insert trigger from
-- 20261117020000). A seller who waited weeks for KYC lost trial days they could not use.
-- Now: the first time any shop of the business becomes 'active' (KYC approval RPC
-- approve_kyc_vendor sets vendors.status = 'active'), trial_ends_at is reset to
-- approval time + 1 month, exactly once (trial_started_at records that it happened).
-- Later suspend / re-activate cycles never restart the trial.
-- Businesses with an active shop are backfilled as already started (trial_ends_at untouched).
-- greatest() keeps any longer window an admin already granted (e.g. an extension).
-- Backfill scope (King, 12 Dec: "backfill only shops that are already active"): vendors has no
-- approval timestamp, so a business whose shop was approved earlier but is suspended today is
-- NOT backfilled. On prod that set is the 3 demo businesses, which stay suspended for good and
-- are never re-activated; if one ever were, it would get a fresh month on re-activation.
--
-- Down (documented, not auto-run):
--   drop trigger vendors_trial_start_on_approval on public.vendors;
--   drop function public.vendor_trial_start_on_approval();
--   alter table public.vendor_businesses drop column trial_started_at;

alter table public.vendor_businesses
  add column trial_started_at timestamptz;

comment on column public.vendor_businesses.trial_started_at is
  'Set once, when the first shop of the business is approved (vendors.status becomes active); trial_ends_at is then approval + 1 month. NULL = not approved yet. Admin extend/end does not change it.';

-- Backfill: businesses that already have an approved (active) shop keep the trial
-- window they have and count as started. Businesses with no active shop yet stay
-- NULL, so their clock starts at their first approval.
update public.vendor_businesses b
   set trial_started_at = b.created_at
 where b.trial_started_at is null
   and exists (select 1 from public.vendors v
                where v.business_id = b.id and v.status = 'active');

create function public.vendor_trial_start_on_approval() returns trigger
language plpgsql security definer set search_path = pg_catalog, public
as $$
begin
  if new.business_id is null or new.status is distinct from 'active' then
    return new;
  end if;
  if tg_op = 'UPDATE' and old.status is not distinct from 'active' then
    return new;
  end if;
  -- Only the first approval starts the clock; the null check makes it idempotent.
  update public.vendor_businesses b
     set trial_started_at = now(),
         trial_ends_at = greatest(b.trial_ends_at, now() + interval '1 month')
   where b.id = new.business_id
     and b.trial_started_at is null;
  return new;
end;
$$;

create trigger vendors_trial_start_on_approval
  after insert or update of status on public.vendors
  for each row execute function public.vendor_trial_start_on_approval();

revoke all on function public.vendor_trial_start_on_approval() from public, anon, authenticated;
