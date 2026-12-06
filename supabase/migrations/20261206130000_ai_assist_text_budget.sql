-- AI assist for listings: separate text budget, per-vendor daily quota, suggestion audit.
--
-- Additive only (one value update: image quota 20 -> 5, only if still the default).
-- Down (manual):
--   delete from public.platform_config where key in
--     ('ai_assist_monthly_text_cap_usd', 'ai_assist_vendor_daily_text_quota');
--   update public.platform_config set value = '20'::jsonb
--     where key = 'admin_ai_daily_image_quota' and value = '5'::jsonb;
--   drop table if exists public.ai_assist_suggestions;
--   drop table if exists public.ai_assist_spend_monthly;

insert into public.platform_config (key, value, description)
values
  (
    'ai_assist_monthly_text_cap_usd',
    '10'::jsonb,
    'Monthly USD ceiling for listing/category AI text assist; trips its own kill-switch. Separate from the $3 image cap and the Ask Vergeo $15 switch.'
  ),
  (
    'ai_assist_vendor_daily_text_quota',
    '20'::jsonb,
    'Max AI text assist calls per vendor per Lusaka day.'
  )
on conflict (key) do nothing;

update public.platform_config
set value = '5'::jsonb
where key = 'admin_ai_daily_image_quota'
  and value = '20'::jsonb;

create table public.ai_assist_spend_monthly (
  month_key text primary key check (month_key ~ '^\d{4}-\d{2}$'),
  total_usd_micros bigint not null default 0 check (total_usd_micros >= 0),
  killed_at timestamptz,
  admin_reset_at timestamptz,
  updated_at timestamptz not null default timezone('utc', now())
);

create trigger ai_assist_spend_monthly_set_updated_at
  before update on public.ai_assist_spend_monthly
  for each row execute function public.set_updated_at();

alter table public.ai_assist_spend_monthly enable row level security;
alter table public.ai_assist_spend_monthly force row level security;
revoke all on public.ai_assist_spend_monthly from public, anon, authenticated;
grant select, insert, update on public.ai_assist_spend_monthly to service_role;

create table public.ai_assist_suggestions (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid not null,
  actor_role text not null check (actor_role in ('admin', 'vendor')),
  vendor_id uuid,
  subject_kind text not null check (subject_kind in ('product', 'service', 'event')),
  subject_name text not null,
  web_lookup boolean not null default false,
  output jsonb not null default '{}'::jsonb,
  sources jsonb not null default '[]'::jsonb,
  status text not null default 'proposed' check (status in ('proposed', 'accepted', 'rejected')),
  decided_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  check (not web_lookup or actor_role = 'admin')
);

create index ai_assist_suggestions_actor_idx
  on public.ai_assist_suggestions (actor_id, created_at desc);

alter table public.ai_assist_suggestions enable row level security;
alter table public.ai_assist_suggestions force row level security;
revoke all on public.ai_assist_suggestions from public, anon, authenticated;
grant select, insert, update on public.ai_assist_suggestions to service_role;

comment on table public.ai_assist_suggestions is
  'AI text suggestions shown for review. Nothing here publishes; accept/reject is recorded for audit. Web lookup rows (admin only) keep source URLs.';
