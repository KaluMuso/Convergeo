-- Weekly vendor coach drafts (feature flags default OFF; email + in-app only).
-- Reversible (manual):
--   drop table if exists public.vendor_coach_drafts;
--   delete from public.feature_flags where flag in (
--     'vendor_coach', 'vendor_coach_send', 'vendor_coach_ai_polish', 'vendor_coach_native_review'
--   );

insert into public.feature_flags (flag, enabled, description) values
  ('vendor_coach', false,
   'Weekly seller coach: stats → admin review drafts (n8n Monday 08:00 Lusaka).'),
  ('vendor_coach_send', false,
   'When on, approved coach drafts enqueue email + in-app to vendors.'),
  ('vendor_coach_ai_polish', false,
   'Optional OpenRouter tone polish on coach draft body (facts stay from template).'),
  ('vendor_coach_native_review', false,
   'Bemba/Nyanja in-app coach copy signed off (#1382); until on, EN passthrough with ⚠.')
on conflict (flag) do nothing;

create table if not exists public.vendor_coach_drafts (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  owner_user_id uuid not null,
  period_key text not null,
  stats jsonb not null default '{}'::jsonb,
  subject text not null,
  body_text text not null,
  ai_polished boolean not null default false,
  status text not null default 'pending_review'
    check (status in ('pending_review', 'approved', 'rejected', 'sent')),
  created_at timestamptz not null default timezone('utc', now()),
  reviewed_at timestamptz,
  reviewed_by uuid,
  unique (vendor_id, period_key)
);

create index if not exists vendor_coach_drafts_status_created_idx
  on public.vendor_coach_drafts (status, created_at desc);

comment on table public.vendor_coach_drafts is
  'Admin-reviewed weekly coach messages per vendor. Nothing reaches vendors until approved and vendor_coach_send is on.';

alter table public.vendor_coach_drafts enable row level security;
alter table public.vendor_coach_drafts force row level security;

drop policy if exists vendor_coach_drafts_admin_select on public.vendor_coach_drafts;
create policy vendor_coach_drafts_admin_select
  on public.vendor_coach_drafts
  for select
  to authenticated
  using (public.has_role('admin'));

drop policy if exists vendor_coach_drafts_service_all on public.vendor_coach_drafts;
create policy vendor_coach_drafts_service_all
  on public.vendor_coach_drafts
  for all
  to service_role
  using (true)
  with check (true);

revoke all on table public.vendor_coach_drafts from anon;
grant select on table public.vendor_coach_drafts to authenticated;
grant all on table public.vendor_coach_drafts to service_role;