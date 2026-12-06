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
--   drop function if exists public.ai_assist_add_text_spend(text, bigint, bigint);
--   drop function if exists public.ai_assist_reset_text_kill(text);
--
-- Kill switch: the text spend row is keyed by month, so it clears itself at month
-- rollover. Manual reset (also at POST /admin/ai-assist/reset-text-kill):
--   select public.ai_assist_reset_text_kill();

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


-- Atomic spend add: one statement, so concurrent calls cannot lose an increment.
-- Trips the kill switch when the total reaches the cap (and re-trips after a reset
-- once spend is still at or over the cap).
create or replace function public.ai_assist_add_text_spend(
  p_month_key text,
  p_micros bigint,
  p_cap bigint
)
returns table (total_usd_micros bigint, killed boolean)
language plpgsql
security definer
set search_path = public
as $$
begin
  if p_micros < 0 or p_cap <= 0 then
    raise exception 'ai_assist_add_text_spend: invalid arguments';
  end if;
  return query
  insert into public.ai_assist_spend_monthly as s (month_key, total_usd_micros, killed_at)
  values (
    p_month_key,
    p_micros,
    case when p_micros >= p_cap then timezone('utc', now()) end
  )
  on conflict (month_key) do update
  set total_usd_micros = s.total_usd_micros + excluded.total_usd_micros,
      killed_at = case
        when s.total_usd_micros + excluded.total_usd_micros >= p_cap
          and (s.killed_at is null
               or (s.admin_reset_at is not null and s.admin_reset_at >= s.killed_at))
        then timezone('utc', now())
        else s.killed_at
      end
  returning s.total_usd_micros,
    (s.killed_at is not null
     and (s.admin_reset_at is null or s.admin_reset_at < s.killed_at));
end;
$$;

create or replace function public.ai_assist_reset_text_kill(p_month_key text default null)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  v_key text := coalesce(nullif(trim(p_month_key), ''), to_char(timezone('utc', now()), 'YYYY-MM'));
begin
  insert into public.ai_assist_spend_monthly (month_key) values (v_key)
  on conflict (month_key) do nothing;
  update public.ai_assist_spend_monthly
  set admin_reset_at = timezone('utc', now())
  where month_key = v_key and killed_at is not null;
  return found;
end;
$$;

revoke all on function public.ai_assist_add_text_spend(text, bigint, bigint)
  from public, anon, authenticated;
revoke all on function public.ai_assist_reset_text_kill(text)
  from public, anon, authenticated;
grant execute on function public.ai_assist_add_text_spend(text, bigint, bigint) to service_role;
grant execute on function public.ai_assist_reset_text_kill(text) to service_role;

-- Register rate-counter scopes used by AI assist. admin_ai_image / admin_ai_text are
-- bumped by the existing admin category AI quota (f-string scope, so the coverage test
-- never saw them) and were never registered; without them bump_rate_counter raises
-- "invalid rate counter scope". Rebuilds rate_counters_scope_check from the full manifest.
-- Down: delete from private.rate_counter_scope_manifest where scope in
--   ('ai_assist_vendor_text', 'admin_ai_image', 'admin_ai_text'); then rebuild the check.
insert into private.rate_counter_scope_manifest (scope) values
  ('ai_assist_vendor_text'),
  ('admin_ai_image'),
  ('admin_ai_text')
on conflict (scope) do nothing;

do $$
declare
  v_list text;
begin
  select string_agg(quote_literal(scope), ', ' order by scope)
    into v_list
  from private.rate_counter_scope_manifest;
  execute 'alter table public.rate_counters drop constraint if exists rate_counters_scope_check';
  execute format(
    'alter table public.rate_counters add constraint rate_counters_scope_check check (scope in (%s))',
    v_list
  );
end;
$$;
