-- M17 customer clips — schema, RLS, cost guard, guarded lifecycle (spec: docs/plan/m17-customer-clips.md).
--
-- Separate from vendor `video_clips` so pilot ranking, attribution and quotas never mix.
-- Flag `clips_customer` defaults OFF; config `clip_customer_monthly_cap_usd` defaults 3.
--
-- Reversible down (documented):
--   revoke/grant cleanup as needed;
--   drop functions: transition_customer_clip, customer_clip_bump_counter,
--     customer_clip_record_spend, reset_customer_clip_kill_switch,
--     private.guard_customer_clip_status;
--   drop tables (dependency order): customer_clip_reports, customer_clips,
--     customer_clip_consents, customer_clip_spend_monthly;
--   delete from feature_flags where flag = 'clips_customer';
--   delete from platform_config where key = 'clip_customer_monthly_cap_usd';

-- ---------------------------------------------------------------------------
-- Consent + strike suspension (per-user clip right, not the whole account)
-- ---------------------------------------------------------------------------
create table public.customer_clip_consents (
  user_id uuid primary key references public.profiles (id) on delete cascade,
  adult_confirmed_at timestamptz,
  guidelines_version text not null default '1',
  accepted_at timestamptz,
  clips_suspended_until timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger customer_clip_consents_set_updated_at
  before update on public.customer_clip_consents
  for each row execute function public.set_updated_at();

comment on table public.customer_clip_consents is
  'M17 customer clips: 18+ and guidelines acceptance. clips_suspended_until pauses uploads after upheld takedown strikes.';

-- ---------------------------------------------------------------------------
-- Clips (non-shoppable; no vendor_id / product links)
-- ---------------------------------------------------------------------------
create table public.customer_clips (
  id uuid primary key default gen_random_uuid(),
  owner_user_id uuid not null references public.profiles (id) on delete cascade,
  status text not null default 'draft' check (
    status in ('draft', 'screening', 'pending', 'published', 'rejected', 'taken_down')
  ),
  cloudinary_public_id text,
  poster_url text,
  renditions jsonb not null default '{}'::jsonb,
  duration_s integer check (duration_s is null or (duration_s > 0 and duration_s <= 30)),
  caption text check (caption is null or length(btrim(caption)) <= 150),
  view_count integer not null default 0 check (view_count >= 0),
  published_at timestamptz,
  rejection_reason text,
  taken_down_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index customer_clips_published_idx
  on public.customer_clips (published_at desc)
  where status = 'published';

create index customer_clips_owner_status_idx
  on public.customer_clips (owner_user_id, status, created_at desc);

create trigger customer_clips_set_updated_at
  before update on public.customer_clips
  for each row execute function public.set_updated_at();

comment on table public.customer_clips is
  'M17 shopper clips. Public visibility is status=published only; view_count is server-managed.';

comment on column public.customer_clips.duration_s is
  'Customer clip cap: <=30s (CHECK). Vendor clips remain <=60s on video_clips.';

-- Status changes only via transition_customer_clip (txn GUC).
create or replace function private.guard_customer_clip_status()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status is distinct from old.status
     and coalesce(current_setting('vergeo.customer_clip_transition', true), '') <> '1' then
    raise exception 'customer_clips.status changes only via transition_customer_clip'
      using errcode = '42501';
  end if;
  if new.view_count is distinct from old.view_count
     and coalesce(current_setting('vergeo.customer_clip_counter', true), '') <> '1' then
    raise exception 'customer_clips.view_count changes only via customer_clip_bump_counter'
      using errcode = '42501';
  end if;
  return new;
end;
$$;

create trigger customer_clips_guard_status
  before update on public.customer_clips
  for each row execute function private.guard_customer_clip_status();

-- ---------------------------------------------------------------------------
-- Reports — one per (clip, reporter)
-- ---------------------------------------------------------------------------
create table public.customer_clip_reports (
  id uuid primary key default gen_random_uuid(),
  clip_id uuid not null references public.customer_clips (id) on delete cascade,
  reporter_id uuid not null references public.profiles (id) on delete cascade,
  reason text not null check (length(btrim(reason)) between 1 and 500),
  created_at timestamptz not null default now(),
  unique (clip_id, reporter_id)
);

create index customer_clip_reports_clip_idx
  on public.customer_clip_reports (clip_id, created_at desc);

-- ---------------------------------------------------------------------------
-- Monthly cost accounting (separate kill switch from vendor clip_spend_monthly)
-- ---------------------------------------------------------------------------
create table public.customer_clip_spend_monthly (
  month_key text primary key check (month_key ~ '^[0-9]{4}-[0-9]{2}$'),
  total_usd_micros bigint not null default 0 check (total_usd_micros >= 0),
  clips_transcoded integer not null default 0 check (clips_transcoded >= 0),
  bytes_served bigint not null default 0 check (bytes_served >= 0),
  killed_at timestamptz,
  admin_reset_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

comment on table public.customer_clip_spend_monthly is
  'M17 customer-clip monthly Cloudinary cost (micro-USD). Independent of clip_spend_monthly.';

create trigger customer_clip_spend_monthly_set_updated_at
  before update on public.customer_clip_spend_monthly
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- Server-managed view counter
-- ---------------------------------------------------------------------------
create or replace function public.customer_clip_bump_counter(
  p_clip_id uuid,
  p_delta integer
)
returns integer
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  new_value integer;
begin
  perform set_config('vergeo.customer_clip_counter', '1', true);
  update public.customer_clips
     set view_count = greatest(0, view_count + greatest(p_delta, 0))
   where id = p_clip_id
   returning view_count into new_value;
  perform set_config('vergeo.customer_clip_counter', '', true);

  if new_value is null then
    raise exception 'customer_clip_bump_counter: clip % not found', p_clip_id
      using errcode = 'P0002';
  end if;
  return new_value;
end;
$$;

comment on function public.customer_clip_bump_counter(uuid, integer) is
  'Only path that moves customer_clips.view_count. service_role only.';

revoke all on function public.customer_clip_bump_counter(uuid, integer) from public;
revoke execute on function public.customer_clip_bump_counter(uuid, integer)
  from public, anon, authenticated;
grant execute on function public.customer_clip_bump_counter(uuid, integer) to service_role;

-- ---------------------------------------------------------------------------
-- Guarded lifecycle + audit_log row per transition
-- ---------------------------------------------------------------------------
create or replace function public.transition_customer_clip(
  p_clip_id uuid,
  p_to text,
  p_actor uuid,
  p_reason text default null
)
returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  c public.customer_clips%rowtype;
  renditions jsonb;
  affected integer;
begin
  if p_to not in ('screening', 'pending', 'published', 'rejected', 'taken_down') then
    raise exception 'unknown target status %', p_to using errcode = '22023';
  end if;

  select * into c from public.customer_clips where id = p_clip_id for update;
  if not found then
    raise exception 'customer clip not found' using errcode = 'P0002';
  end if;

  if not (
    (c.status = 'draft' and p_to = 'screening')
    or (c.status = 'screening' and p_to in ('pending', 'rejected'))
    or (c.status = 'pending' and p_to in ('published', 'rejected'))
    or (c.status = 'published' and p_to = 'taken_down')
  ) then
    raise exception 'customer_clip_invalid_transition: % -> %', c.status, p_to
      using errcode = '55000';
  end if;

  if p_to in ('rejected', 'taken_down') and coalesce(btrim(p_reason), '') = '' then
    raise exception 'customer_clip_reason_required' using errcode = '22023';
  end if;

  if p_to = 'published' then
    renditions := c.renditions;
    if coalesce(c.poster_url, '') = '' then
      raise exception 'customer_clip_media_not_ready: poster missing' using errcode = '22023';
    end if;
    if c.duration_s is null or c.duration_s <= 0 or c.duration_s > 30 then
      raise exception 'customer_clip_media_not_ready: duration invalid' using errcode = '22023';
    end if;
    if not (renditions ? '480p') then
      raise exception 'customer_clip_media_not_ready: 480p rendition missing' using errcode = '22023';
    end if;
  end if;

  perform set_config('vergeo.customer_clip_transition', '1', true);
  update public.customer_clips
     set status = p_to,
         published_at = case when p_to = 'published' then timezone('utc', now()) else published_at end,
         taken_down_at = case when p_to = 'taken_down' then timezone('utc', now()) else taken_down_at end,
         rejection_reason = case
           when p_to = 'rejected' then nullif(btrim(p_reason), '')
           when p_to = 'taken_down' then coalesce(nullif(btrim(p_reason), ''), rejection_reason)
           else rejection_reason
         end
   where id = p_clip_id
     and status = c.status;
  get diagnostics affected = row_count;
  perform set_config('vergeo.customer_clip_transition', '', true);

  if affected = 0 then
    raise exception 'customer_clip_transition_conflict' using errcode = '55000';
  end if;

  insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
  values (
    p_actor,
    'customer_clip.transition',
    'customer_clip',
    p_clip_id,
    jsonb_build_object('status', c.status),
    jsonb_build_object(
      'status', p_to,
      'reason', nullif(btrim(p_reason), '')
    )
  );

  return p_to;
end;
$$;

comment on function public.transition_customer_clip(uuid, text, uuid, text) is
  'M17 customer clip lifecycle. Relative from-state in UPDATE; audit_log per transition.';

revoke all on function public.transition_customer_clip(uuid, text, uuid, text)
  from public, anon, authenticated;
grant execute on function public.transition_customer_clip(uuid, text, uuid, text)
  to service_role;

-- ---------------------------------------------------------------------------
-- Customer cost guard (mirrors clip_record_spend; separate table)
-- ---------------------------------------------------------------------------
create or replace function public.customer_clip_record_spend(
  p_month_key text,
  p_usd_micros bigint,
  p_clips integer,
  p_bytes bigint,
  p_cap_usd_micros bigint
)
returns bigint
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  new_total bigint;
begin
  if p_month_key !~ '^[0-9]{4}-[0-9]{2}$' then
    raise exception 'customer_clip_record_spend: invalid month key %', p_month_key
      using errcode = 'check_violation';
  end if;

  insert into public.customer_clip_spend_monthly (month_key, total_usd_micros, clips_transcoded, bytes_served)
  values (p_month_key, greatest(0, p_usd_micros), greatest(0, p_clips), greatest(0, p_bytes))
  on conflict (month_key) do update
    set total_usd_micros = public.customer_clip_spend_monthly.total_usd_micros + greatest(0, p_usd_micros),
        clips_transcoded = public.customer_clip_spend_monthly.clips_transcoded + greatest(0, p_clips),
        bytes_served = public.customer_clip_spend_monthly.bytes_served + greatest(0, p_bytes)
  returning total_usd_micros into new_total;

  if p_cap_usd_micros > 0 and new_total >= p_cap_usd_micros then
    update public.customer_clip_spend_monthly
       set killed_at = timezone('utc', now())
     where month_key = p_month_key
       and (
         killed_at is null
         or (admin_reset_at is not null and admin_reset_at >= killed_at)
       );
  end if;

  return new_total;
end;
$$;

revoke all on function public.customer_clip_record_spend(text, bigint, integer, bigint, bigint)
  from public;
revoke execute on function public.customer_clip_record_spend(text, bigint, integer, bigint, bigint)
  from public, anon, authenticated;
grant execute on function public.customer_clip_record_spend(text, bigint, integer, bigint, bigint)
  to service_role;

create or replace function public.reset_customer_clip_kill_switch(p_month_key text)
returns boolean
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  affected integer;
begin
  update public.customer_clip_spend_monthly
     set admin_reset_at = timezone('utc', now())
   where month_key = p_month_key
     and killed_at is not null;
  get diagnostics affected = row_count;
  return affected > 0;
end;
$$;

revoke all on function public.reset_customer_clip_kill_switch(text) from public;
revoke execute on function public.reset_customer_clip_kill_switch(text)
  from public, anon, authenticated;
grant execute on function public.reset_customer_clip_kill_switch(text) to service_role;

-- ---------------------------------------------------------------------------
-- RLS — FORCE on every new table
-- ---------------------------------------------------------------------------
alter table public.customer_clip_consents enable row level security;
alter table public.customer_clip_consents force row level security;
alter table public.customer_clips enable row level security;
alter table public.customer_clips force row level security;
alter table public.customer_clip_reports enable row level security;
alter table public.customer_clip_reports force row level security;
alter table public.customer_clip_spend_monthly enable row level security;
alter table public.customer_clip_spend_monthly force row level security;

create policy customer_clips_public_published_select
  on public.customer_clips
  for select
  using (status = 'published');

comment on policy customer_clips_public_published_select on public.customer_clips is
  'Instant-hide: only published rows are public; takedown stops matching immediately.';

create policy customer_clips_owner_select
  on public.customer_clips
  for select
  to authenticated
  using (owner_user_id = (select auth.uid()));

create policy customer_clips_admin_select
  on public.customer_clips
  for select
  to authenticated
  using (public.has_role('admin'));

create policy customer_clip_consents_owner_select
  on public.customer_clip_consents
  for select
  to authenticated
  using (user_id = (select auth.uid()));

create policy customer_clip_consents_admin_select
  on public.customer_clip_consents
  for select
  to authenticated
  using (public.has_role('admin'));

create policy customer_clip_reports_admin_select
  on public.customer_clip_reports
  for select
  to authenticated
  using (public.has_role('admin'));

create policy customer_clip_spend_monthly_admin_select
  on public.customer_clip_spend_monthly
  for select
  to authenticated
  using (public.has_role('admin'));

-- ---------------------------------------------------------------------------
-- Grants — no client writes on clips/consents/spend/reports; API uses service role
-- ---------------------------------------------------------------------------
revoke select on public.customer_clips from anon, authenticated;
grant select (
  id,
  status,
  cloudinary_public_id,
  poster_url,
  renditions,
  duration_s,
  caption,
  view_count,
  published_at,
  rejection_reason,
  taken_down_at,
  created_at,
  updated_at
) on public.customer_clips to anon, authenticated;
grant select on public.customer_clip_consents to authenticated;
grant select on public.customer_clip_spend_monthly to authenticated;

grant select, insert, update, delete on public.customer_clips to service_role;
grant select, insert, update, delete on public.customer_clip_consents to service_role;
grant select, insert, update, delete on public.customer_clip_reports to service_role;
grant select, insert, update, delete on public.customer_clip_spend_monthly to service_role;

-- ---------------------------------------------------------------------------
-- Config gates
-- ---------------------------------------------------------------------------
insert into public.feature_flags (flag, enabled, description) values
  (
    'clips_customer',
    false,
    'M17 customer clips — shopper upload + feed after admin approval. Requires master clips flag ON. Default OFF.'
  )
on conflict (flag) do nothing;

insert into public.platform_config (key, value, description) values
  (
    'clip_customer_monthly_cap_usd',
    '3'::jsonb,
    'M17 customer-clip monthly Cloudinary cost ceiling (whole USD). Trips customer uploads only; vendor clip_spend_monthly is separate.'
  )
on conflict (key) do nothing;