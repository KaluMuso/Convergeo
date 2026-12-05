-- Admin category AI assist: feature flag, cost log, monthly spend guard, native-locale review.
--
-- Additive only. Down (manual):
--   delete from public.feature_flags where flag = 'admin_ai_assist';
--   delete from public.platform_config where key like 'admin_ai_%';
--   drop table if exists public.admin_ai_cost_log;
--   drop table if exists public.admin_ai_spend_monthly;
--   alter table public.category_presentations drop column if exists banner_title_native_review;
--   alter table public.category_presentations drop column if exists banner_description_native_review;

insert into public.feature_flags (flag, enabled)
values ('admin_ai_assist', false)
on conflict (flag) do nothing;

insert into public.platform_config (key, value, description)
values
  (
    'admin_ai_daily_image_quota',
    '20'::jsonb,
    'Platform-wide daily cap on category AI image generations (Cloudinary).'
  ),
  (
    'admin_ai_daily_text_quota',
    '100'::jsonb,
    'Platform-wide daily cap on category AI text calls (OpenRouter).'
  ),
  (
    'admin_ai_monthly_cap_usd',
    '3'::jsonb,
    'Monthly USD ceiling for admin category AI; trips kill-switch like Ask Vergeo.'
  ),
  (
    'admin_ai_model_rates',
    '{"default": "0.15", "image_gen": "0.04"}'::jsonb,
    'USD rates for admin category AI cost estimates (per 1M tokens or per image unit).'
  )
on conflict (key) do nothing;

create table public.admin_ai_cost_log (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid,
  kind text not null check (kind in ('image', 'text')),
  action text not null,
  model text,
  units integer not null default 0 check (units >= 0),
  est_cost_usd_micros bigint not null default 0 check (est_cost_usd_micros >= 0),
  outcome text not null check (outcome in ('success', 'failure')),
  detail jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now())
);

create index admin_ai_cost_log_created_at_idx on public.admin_ai_cost_log (created_at desc);

alter table public.admin_ai_cost_log enable row level security;
alter table public.admin_ai_cost_log force row level security;
revoke all on public.admin_ai_cost_log from public, anon, authenticated;
grant select, insert on public.admin_ai_cost_log to service_role;

comment on table public.admin_ai_cost_log is
  'Audit of admin category AI calls (image/text), success or failure, with estimated micro-USD cost.';

create table public.admin_ai_spend_monthly (
  month_key text primary key check (month_key ~ '^\d{4}-\d{2}$'),
  total_usd_micros bigint not null default 0 check (total_usd_micros >= 0),
  killed_at timestamptz,
  admin_reset_at timestamptz,
  updated_at timestamptz not null default timezone('utc', now())
);

create trigger admin_ai_spend_monthly_set_updated_at
  before update on public.admin_ai_spend_monthly
  for each row execute function public.set_updated_at();

alter table public.admin_ai_spend_monthly enable row level security;
alter table public.admin_ai_spend_monthly force row level security;
revoke all on public.admin_ai_spend_monthly from public, anon, authenticated;
grant select, insert, update on public.admin_ai_spend_monthly to service_role;

alter table public.category_presentations
  add column if not exists banner_title_native_review jsonb not null default '{}'::jsonb,
  add column if not exists banner_description_native_review jsonb not null default '{}'::jsonb;

comment on column public.category_presentations.banner_title_native_review is
  'Per-locale review gate for bem/nya title copy: draft (hidden publicly) or reviewed.';
comment on column public.category_presentations.banner_description_native_review is
  'Per-locale review gate for bem/nya description copy: draft (hidden publicly) or reviewed.';