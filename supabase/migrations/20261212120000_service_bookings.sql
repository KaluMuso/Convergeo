-- Appointment slot booking (request -> vendor confirm/decline, no payment).
--
-- Tables:
--   public.service_booking_configs      per-service calendar settings
--   public.service_booking_closed_dates vendor-closed days
--   public.service_booking_requests     slot requests with guarded status
--
-- Status moves only via public.transition_service_booking_request (audited).
-- Capacity is enforced on confirm. No money, no notifications.
--
-- Additive + reversible. Down (in order):
--   drop function if exists public.transition_service_booking_request(uuid, text, uuid);
--   drop function if exists private.guard_service_booking_request_status();
--   drop table if exists public.service_booking_requests;
--   drop table if exists public.service_booking_closed_dates;
--   drop table if exists public.service_booking_configs;
--   delete from private.rate_counter_scope_manifest where scope in
--     ('service_slot_booking_ip','service_slot_booking_user','service_slot_booking_respond');
--   rebuild rate_counters_scope_check from manifest (same DO block as below).

-- ---------------------------------------------------------------------------
-- Rate scopes
-- ---------------------------------------------------------------------------
insert into private.rate_counter_scope_manifest (scope) values
  ('service_slot_booking_ip'),
  ('service_slot_booking_user'),
  ('service_slot_booking_respond')
on conflict (scope) do nothing;

do $$
declare
  scope_list text;
begin
  select string_agg(quote_literal(scope), ', ' order by scope)
    into scope_list
    from private.rate_counter_scope_manifest;
  execute 'alter table public.rate_counters drop constraint if exists rate_counters_scope_check';
  execute format(
    'alter table public.rate_counters add constraint rate_counters_scope_check check (scope in (%s))',
    scope_list
  );
end;
$$;

-- ---------------------------------------------------------------------------
-- Per-service slot calendar config (hours live in services.attributes).
-- ---------------------------------------------------------------------------
create table public.service_booking_configs (
  service_id uuid primary key references public.services (id) on delete cascade,
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  enabled boolean not null default false,
  timezone text not null default 'Africa/Lusaka'
    check (char_length(timezone) between 3 and 64),
  slot_step_min int not null default 15
    check (slot_step_min between 5 and 120 and slot_step_min % 5 = 0),
  buffer_min int not null default 0
    check (buffer_min between 0 and 240 and buffer_min % 5 = 0),
  lead_time_min int not null default 60
    check (lead_time_min between 0 and 10080),
  horizon_days int not null default 14
    check (horizon_days between 1 and 90),
  capacity_per_slot int not null default 1
    check (capacity_per_slot between 1 and 100),
  request_ttl_min int not null default 240
    check (request_ttl_min between 15 and 10080),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index service_booking_configs_vendor_idx
  on public.service_booking_configs (vendor_id);

comment on table public.service_booking_configs is
  'Vendor slot-booking calendar settings. Opening hours are read from services.attributes.hours.';

create trigger service_booking_configs_set_updated_at
  before update on public.service_booking_configs
  for each row
  execute function public.set_updated_at();

alter table public.service_booking_configs enable row level security;
alter table public.service_booking_configs force row level security;

create policy service_booking_configs_public_select
  on public.service_booking_configs for select to anon, authenticated
  using (enabled);

create policy service_booking_configs_vendor_select
  on public.service_booking_configs for select to authenticated
  using (
    exists (
      select 1 from public.vendors v
      where v.id = service_booking_configs.vendor_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy service_booking_configs_admin_select
  on public.service_booking_configs for select to authenticated
  using (public.has_role('admin'));

revoke all on public.service_booking_configs from anon;
grant select on public.service_booking_configs to anon, authenticated;
grant select, insert, update, delete on public.service_booking_configs to service_role;

-- ---------------------------------------------------------------------------
-- Closed dates
-- ---------------------------------------------------------------------------
create table public.service_booking_closed_dates (
  service_id uuid not null references public.services (id) on delete cascade,
  closed_on date not null,
  note text check (note is null or char_length(note) <= 200),
  primary key (service_id, closed_on)
);

alter table public.service_booking_closed_dates enable row level security;
alter table public.service_booking_closed_dates force row level security;

create policy service_booking_closed_dates_public_select
  on public.service_booking_closed_dates for select to anon, authenticated
  using (
    exists (
      select 1 from public.service_booking_configs c
      where c.service_id = service_booking_closed_dates.service_id
        and c.enabled
    )
  );

create policy service_booking_closed_dates_vendor_select
  on public.service_booking_closed_dates for select to authenticated
  using (
    exists (
      select 1
      from public.service_booking_configs cfg
      join public.vendors v on v.id = cfg.vendor_id
      where cfg.service_id = service_booking_closed_dates.service_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy service_booking_closed_dates_admin_select
  on public.service_booking_closed_dates for select to authenticated
  using (public.has_role('admin'));

revoke all on public.service_booking_closed_dates from anon;
grant select on public.service_booking_closed_dates to anon, authenticated;
grant select, insert, update, delete on public.service_booking_closed_dates to service_role;

-- ---------------------------------------------------------------------------
-- Slot booking requests
-- ---------------------------------------------------------------------------
create table public.service_booking_requests (
  id uuid primary key default gen_random_uuid(),
  service_id uuid not null references public.services (id) on delete cascade,
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  customer_id uuid not null references auth.users (id) on delete cascade,
  package_id uuid references public.service_packages (id) on delete set null,
  slot_start timestamptz not null,
  slot_end timestamptz not null,
  duration_min int not null check (duration_min between 5 and 480 and duration_min % 5 = 0),
  staff_preference text check (staff_preference is null or char_length(staff_preference) <= 60),
  note text check (note is null or char_length(note) <= 2000),
  idempotency_key text not null check (char_length(idempotency_key) between 8 and 128),
  status text not null default 'requested'
    check (status in ('requested', 'confirmed', 'declined', 'cancelled', 'expired')),
  expires_at timestamptz not null,
  responded_at timestamptz,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint service_booking_requests_slot_order_chk check (slot_end > slot_start),
  constraint service_booking_requests_idem unique (customer_id, service_id, idempotency_key)
);

create index service_booking_requests_service_slot_idx
  on public.service_booking_requests (service_id, slot_start, slot_end, status);
create index service_booking_requests_vendor_status_idx
  on public.service_booking_requests (vendor_id, status, created_at desc);
create index service_booking_requests_customer_idx
  on public.service_booking_requests (customer_id, created_at desc);
create index service_booking_requests_expires_idx
  on public.service_booking_requests (expires_at)
  where status = 'requested';

create trigger service_booking_requests_set_updated_at
  before update on public.service_booking_requests
  for each row
  execute function public.set_updated_at();

create or replace function private.guard_service_booking_request_status()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status is distinct from old.status
     and coalesce(current_setting('vergeo.service_booking_transition', true), '') <> '1' then
    raise exception 'service_booking_requests.status changes only via transition_service_booking_request'
      using errcode = '42501';
  end if;
  return new;
end;
$$;

create trigger service_booking_requests_guard_status
  before update on public.service_booking_requests
  for each row
  execute function private.guard_service_booking_request_status();

alter table public.service_booking_requests enable row level security;
alter table public.service_booking_requests force row level security;

create policy service_booking_requests_customer_select
  on public.service_booking_requests for select to authenticated
  using (customer_id = (select auth.uid()));

create policy service_booking_requests_vendor_select
  on public.service_booking_requests for select to authenticated
  using (
    exists (
      select 1 from public.vendors v
      where v.id = service_booking_requests.vendor_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy service_booking_requests_admin_select
  on public.service_booking_requests for select to authenticated
  using (public.has_role('admin'));

revoke all on public.service_booking_requests from anon;
grant select on public.service_booking_requests to authenticated;
grant select, insert, update on public.service_booking_requests to service_role;

-- ---------------------------------------------------------------------------
-- Guarded transitions (capacity on confirm; idempotent repeat confirm).
-- ---------------------------------------------------------------------------
create or replace function public.transition_service_booking_request(
  p_request_id uuid,
  p_to text,
  p_actor uuid
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  r public.service_booking_requests%rowtype;
  cfg public.service_booking_configs%rowtype;
  is_vendor boolean;
  occupying int;
begin
  select * into r from public.service_booking_requests where id = p_request_id for update;
  if not found then
    raise exception 'booking request not found' using errcode = 'P0002';
  end if;

  select exists (
    select 1 from public.vendors v where v.id = r.vendor_id and v.owner_user_id = p_actor
  ) into is_vendor;

  if r.status = p_to then
    if p_to = 'confirmed' and not is_vendor then
      raise exception 'only the vendor may confirm' using errcode = '42501';
    end if;
    if p_to = 'declined' and not is_vendor then
      raise exception 'only the vendor may decline' using errcode = '42501';
    end if;
    if p_to = 'cancelled' and r.customer_id is distinct from p_actor then
      raise exception 'only the customer may cancel' using errcode = '42501';
    end if;
    return p_to;
  end if;

  if p_to = 'confirmed' then
    if not is_vendor then
      raise exception 'only the vendor may confirm' using errcode = '42501';
    end if;
    if r.status <> 'requested' then
      raise exception 'invalid transition % -> %', r.status, p_to using errcode = '55000';
    end if;
    if r.expires_at <= timezone('utc', now()) then
      raise exception 'booking request expired' using errcode = '55000';
    end if;
    select * into cfg from public.service_booking_configs where service_id = r.service_id for update;
    if not found or not cfg.enabled then
      raise exception 'slot booking disabled for service' using errcode = '55000';
    end if;
    perform 1
    from public.service_booking_requests o
    where o.service_id = r.service_id
      and o.id <> r.id
      and o.status in ('requested', 'confirmed')
      and (
        o.status <> 'requested'
        or o.expires_at > timezone('utc', now())
      )
      and tstzrange(
        o.slot_start - make_interval(mins => cfg.buffer_min),
        o.slot_end + make_interval(mins => cfg.buffer_min),
        '[)'
      ) && tstzrange(r.slot_start, r.slot_end, '[)')
    for update;
    select count(*)::int into occupying
    from public.service_booking_requests o
    where o.service_id = r.service_id
      and o.id <> r.id
      and o.status in ('requested', 'confirmed')
      and (
        o.status <> 'requested'
        or o.expires_at > timezone('utc', now())
      )
      and tstzrange(
        o.slot_start - make_interval(mins => cfg.buffer_min),
        o.slot_end + make_interval(mins => cfg.buffer_min),
        '[)'
      ) && tstzrange(r.slot_start, r.slot_end, '[)');
    if occupying >= cfg.capacity_per_slot then
      raise exception 'slot capacity exceeded' using errcode = '55000';
    end if;
  elsif p_to = 'declined' then
    if not is_vendor then
      raise exception 'only the vendor may decline' using errcode = '42501';
    end if;
    if r.status <> 'requested' then
      raise exception 'invalid transition % -> %', r.status, p_to using errcode = '55000';
    end if;
  elsif p_to = 'cancelled' then
    if r.customer_id is distinct from p_actor then
      raise exception 'only the customer may cancel' using errcode = '42501';
    end if;
    if r.status not in ('requested', 'confirmed') then
      raise exception 'invalid transition % -> %', r.status, p_to using errcode = '55000';
    end if;
  elsif p_to = 'expired' then
    if r.status <> 'requested' then
      raise exception 'invalid transition % -> %', r.status, p_to using errcode = '55000';
    end if;
    if r.expires_at > timezone('utc', now()) and p_actor is not null then
      raise exception 'request has not expired yet' using errcode = '55000';
    end if;
  else
    raise exception 'unknown target status %', p_to using errcode = '22023';
  end if;

  perform set_config('vergeo.service_booking_transition', '1', true);
  update public.service_booking_requests
     set status = p_to,
         responded_at = case
           when p_to in ('confirmed', 'declined') then timezone('utc', now())
           else responded_at
         end
   where id = p_request_id;
  perform set_config('vergeo.service_booking_transition', '', true);

  insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
  values (
    p_actor,
    'service_booking_request.' || p_to,
    'service_booking_request',
    p_request_id,
    jsonb_build_object('status', r.status),
    jsonb_build_object('status', p_to)
  );
  return p_to;
end;
$$;

revoke all on function public.transition_service_booking_request(uuid, text, uuid)
  from public, anon, authenticated;
grant execute on function public.transition_service_booking_request(uuid, text, uuid)
  to service_role;

revoke all on function private.guard_service_booking_request_status() from public, anon, authenticated;