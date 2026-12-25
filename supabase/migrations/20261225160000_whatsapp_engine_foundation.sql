-- WhatsApp engine foundation (issues #1837 to #1841, #1844, #1845). Additive only.
--
-- Everything here is unused until an admin switches a flag on. All flags below start OFF.
-- 1. platform_config: Meta rate card and spending caps (integer micro-USD, never floats).
-- 2. wa_events: one row per inbound message we handled, for replay protection and audit.
--    It never stores the message text, the phone number or Meta's message id (that id
--    encodes the phone number), only a hash of the id.
-- 3. wa_sessions: who is talking, where they are in the menu, and when they last wrote.
-- 4. admin_whatsapp_allowlist: the numbers an admin may use, bound to an admin profile.
-- 5. wa_confirmations: a change waits here until the same phone taps Confirm (10 minutes).
-- 6. wa_handoffs / wa_handoff_replies: "Talk to a person" tickets and the human answers.
-- 7. wa_spend_ledger, wa_spend_alerts, wa_billing_imports: estimated cost and hard caps.
-- 8. Rate scopes for the engine.
--
-- Every table is service-role only: row level security on and forced, no client grants, no
-- client policies.
--
-- Rollback, in this order:
--   drop trigger whatsapp_zz_engine_phone_change on public.profiles;
--   drop trigger whatsapp_zz_engine_vendor_change on public.vendors;
--   drop trigger wa_engine_binding_change on public.whatsapp_vendor_numbers;
--   drop function private.wa_engine_on_phone_change(), private.wa_engine_on_vendor_change(),
--     private.wa_engine_on_binding_change();
--   drop function public.wa_open_event, public.wa_open_handoff, public.wa_reserve_spend,
--     public.wa_settle_spend, public.wa_config_bigint, public.wa_engine_purge;
--   alter table public.whatsapp_inbound_messages drop column handoff_id;
--   drop table public.wa_billing_imports, public.wa_spend_alerts, public.wa_spend_ledger,
--     public.wa_handoff_replies, public.wa_handoffs, public.wa_confirmations,
--     public.admin_whatsapp_allowlist, public.wa_sessions, public.wa_events;
--   delete the seeded platform_config and feature_flags rows. The rate scopes can stay.

-- 1. Rate card and caps -------------------------------------------------------------------

insert into public.platform_config (key, value, description) values
  ('wa_rate_marketing_usd_micro', '22500'::jsonb,
   'WhatsApp marketing message, Rest of Africa, micro-USD each (Meta list rate from 1 Oct 2026).'),
  ('wa_rate_utility_usd_micro', '4000'::jsonb,
   'WhatsApp utility message, Rest of Africa, micro-USD each (Meta list rate from 1 Oct 2026).'),
  ('wa_rate_authentication_usd_micro', '4000'::jsonb,
   'WhatsApp sign-in code message, Rest of Africa, micro-USD each (Meta list rate from 1 Oct 2026).'),
  ('wa_rate_service_usd_micro', '4000'::jsonb,
   'WhatsApp service reply, Rest of Africa, micro-USD each after the free allowance.'),
  ('wa_service_free_monthly', '1000'::jsonb,
   'Free WhatsApp service replies per month for our number.'),
  ('wa_cap_total_usd_micro', '60000000'::jsonb,
   'Monthly WhatsApp budget, micro-USD ($60).'),
  ('wa_cap_marketing_usd_micro', '15000000'::jsonb,
   'Part of the WhatsApp budget that marketing may use, micro-USD ($15).'),
  ('wa_budget_alert_pct', '80'::jsonb,
   'Alert when WhatsApp spending reaches this percent of the monthly budget.'),
  ('wa_emergency_cap_pct', '125'::jsonb,
   'Above this percent of the budget nothing goes out on WhatsApp; email is used instead.'),
  ('wa_unknown_daily_replies', '10'::jsonb,
   'Most automatic replies a day to a WhatsApp number we do not recognise.')
on conflict (key) do nothing;

insert into public.feature_flags (flag, enabled, description) values
  ('whatsapp_engine', false, 'Master switch for the WhatsApp menu engine.'),
  ('wa_persona_unknown', false, 'WhatsApp menu for numbers we do not recognise.'),
  ('wa_persona_customer', false, 'WhatsApp menu for customers with a confirmed phone.'),
  ('wa_persona_vendor', false, 'WhatsApp menu for shops whose number an admin has bound.'),
  ('wa_persona_courier', false, 'WhatsApp menu for couriers whose number an admin has bound.'),
  ('wa_persona_admin', false, 'WhatsApp menu for admins on the WhatsApp allowlist.'),
  ('wa_spend_guard', false, 'Count WhatsApp spending and enforce the monthly caps.'),
  ('wa_marketing', false, 'Allow marketing messages on WhatsApp while the spend guard is on.')
on conflict (flag) do nothing;

-- 2. Sessions and events --------------------------------------------------------------------

create table public.wa_sessions (
  id uuid primary key default gen_random_uuid(),
  phone text not null unique check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  -- The menu the person chose when their number fits more than one. Identity is checked again
  -- on every message; this only remembers the choice.
  persona text check (persona in ('admin', 'vendor', 'courier', 'customer', 'unknown')),
  profile_id uuid references public.profiles (id) on delete cascade,
  vendor_id uuid references public.vendors (id) on delete cascade,
  node text not null default 'root' check (char_length(node) between 1 and 60),
  state jsonb not null default '{}'::jsonb check (jsonb_typeof(state) = 'object'),
  started_at timestamptz not null default now(),
  last_inbound_at timestamptz not null default now()
);

create index wa_sessions_profile_idx on public.wa_sessions (profile_id) where profile_id is not null;
create index wa_sessions_vendor_idx on public.wa_sessions (vendor_id) where vendor_id is not null;
create index wa_sessions_last_inbound_idx on public.wa_sessions (last_inbound_at);

comment on column public.wa_sessions.last_inbound_at is
  'When the person last wrote to us. A free-form reply is only allowed for 24 hours after this.';

create table public.wa_events (
  id uuid primary key default gen_random_uuid(),
  -- SHA-256 of Meta's message id. Unique: a redelivered message is handled once.
  message_hash text not null unique check (message_hash ~ '^[0-9a-f]{64}$'),
  session_id uuid references public.wa_sessions (id) on delete set null,
  message_type text not null default 'unknown' check (char_length(message_type) <= 32),
  persona text,
  action text check (action is null or char_length(action) <= 80),
  outcome text not null default 'received' check (char_length(outcome) <= 40),
  entity_id uuid,
  received_at timestamptz not null default now(),
  finished_at timestamptz
);

create index wa_events_session_idx on public.wa_events (session_id);
create index wa_events_received_idx on public.wa_events (received_at);

-- Record one inbound message and open (or refresh) the sender's session, in one transaction.
-- Returns {"new": false} for a message we already have.
create function public.wa_open_event(
  p_message_hash text,
  p_phone text,
  p_message_type text,
  p_sent_at timestamptz
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_event uuid;
  v_sent timestamptz := least(coalesce(p_sent_at, now()), now());
  v_session public.wa_sessions;
begin
  insert into public.wa_events (message_hash, message_type)
  values (p_message_hash, left(coalesce(p_message_type, 'unknown'), 32))
  on conflict (message_hash) do nothing
  returning id into v_event;
  if v_event is null then
    return jsonb_build_object('new', false);
  end if;

  insert into public.wa_sessions as s (phone, last_inbound_at)
  values (p_phone, v_sent)
  on conflict (phone) do update set
    -- A session ends after 24 hours of silence: the next message starts from the main menu.
    persona = case when s.last_inbound_at < v_sent - interval '24 hours' then null else s.persona end,
    profile_id = case when s.last_inbound_at < v_sent - interval '24 hours' then null else s.profile_id end,
    vendor_id = case when s.last_inbound_at < v_sent - interval '24 hours' then null else s.vendor_id end,
    node = case when s.last_inbound_at < v_sent - interval '24 hours' then 'root' else s.node end,
    state = case when s.last_inbound_at < v_sent - interval '24 hours' then '{}'::jsonb else s.state end,
    started_at = case when s.last_inbound_at < v_sent - interval '24 hours' then now() else s.started_at end,
    -- Never backwards: messages can arrive out of order.
    last_inbound_at = greatest(s.last_inbound_at, v_sent)
  returning * into v_session;

  update public.wa_events set session_id = v_session.id where id = v_event;

  return jsonb_build_object(
    'new', true,
    'event_id', v_event,
    'session_id', v_session.id,
    'persona', v_session.persona,
    'node', v_session.node,
    'state', v_session.state
  );
end;
$$;

-- 3. Admin allowlist ------------------------------------------------------------------------

create table public.admin_whatsapp_allowlist (
  id uuid primary key default gen_random_uuid(),
  profile_id uuid not null references public.profiles (id) on delete cascade,
  phone text not null check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  added_by uuid not null,
  added_at timestamptz not null default now(),
  revoked_at timestamptz
);

create unique index admin_whatsapp_allowlist_live_phone_uidx
  on public.admin_whatsapp_allowlist (phone) where revoked_at is null;
create index admin_whatsapp_allowlist_profile_idx on public.admin_whatsapp_allowlist (profile_id);

-- 4. Confirm step ---------------------------------------------------------------------------

create table public.wa_confirmations (
  id uuid primary key default gen_random_uuid(),
  -- SHA-256 of the one-time value on the Confirm button. The value itself is never stored.
  button_hash text not null unique check (button_hash ~ '^[0-9a-f]{64}$'),
  phone text not null check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  persona text not null,
  action text not null check (char_length(action) between 1 and 80),
  params jsonb not null default '{}'::jsonb check (jsonb_typeof(params) = 'object'),
  -- SHA-256 of phone + persona + action + params, checked again when the button is tapped.
  action_hash text not null check (action_hash ~ '^[0-9a-f]{64}$'),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  consumed_at timestamptz,
  check (expires_at <= created_at + interval '10 minutes')
);

create index wa_confirmations_phone_live_idx
  on public.wa_confirmations (phone) where consumed_at is null;
create index wa_confirmations_expires_idx on public.wa_confirmations (expires_at);

-- 5. Talk to a person -----------------------------------------------------------------------

create table public.wa_handoffs (
  id uuid primary key default gen_random_uuid(),
  phone text not null check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  profile_id uuid references public.profiles (id) on delete cascade,
  persona text not null default 'unknown',
  status text not null default 'open' check (status in ('open', 'answered', 'closed')),
  opened_at timestamptz not null default now(),
  -- When a person should have answered by (service target, shown on the admin board).
  due_at timestamptz not null,
  first_reply_at timestamptz,
  closed_at timestamptz,
  closed_by uuid
);

create index wa_handoffs_phone_idx on public.wa_handoffs (phone, opened_at desc);
create index wa_handoffs_open_idx on public.wa_handoffs (due_at) where status <> 'closed';
create index wa_handoffs_profile_idx on public.wa_handoffs (profile_id) where profile_id is not null;

create table public.wa_handoff_replies (
  id uuid primary key default gen_random_uuid(),
  handoff_id uuid not null references public.wa_handoffs (id) on delete cascade,
  author_id uuid not null,
  body text not null check (char_length(body) between 1 and 1000),
  created_at timestamptz not null default now()
);

create index wa_handoff_replies_handoff_idx on public.wa_handoff_replies (handoff_id, created_at);

alter table public.whatsapp_inbound_messages
  add column if not exists handoff_id uuid references public.wa_handoffs (id) on delete set null;
create index if not exists whatsapp_inbound_messages_handoff_idx
  on public.whatsapp_inbound_messages (handoff_id) where handoff_id is not null;

-- One ticket per person and number per 24 hours, whatever happens at the same moment. A ticket
-- that belongs to another account is never joined: numbers change hands.
create function public.wa_open_handoff(
  p_phone text,
  p_profile_id uuid,
  p_persona text,
  p_due_at timestamptz
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_id uuid;
begin
  perform pg_advisory_xact_lock(hashtextextended('wa_handoff:' || p_phone, 0));
  select h.id into v_id
    from public.wa_handoffs h
   where h.phone = p_phone and h.opened_at > now() - interval '24 hours'
     and (h.profile_id is null or h.profile_id = p_profile_id)
   order by h.opened_at desc
   limit 1;
  if v_id is not null then
    -- They asked again after we answered or closed it: same ticket, back in the queue.
    update public.wa_handoffs
       set status = 'open', closed_at = null, closed_by = null, due_at = p_due_at
     where id = v_id and status <> 'open';
    update public.wa_handoffs set profile_id = p_profile_id
     where id = v_id and profile_id is null and p_profile_id is not null;
    return jsonb_build_object('id', v_id, 'new', false);
  end if;
  insert into public.wa_handoffs (phone, profile_id, persona, due_at)
  values (p_phone, p_profile_id, coalesce(p_persona, 'unknown'), p_due_at)
  returning id into v_id;
  return jsonb_build_object('id', v_id, 'new', true);
end;
$$;

-- 6. Spending -------------------------------------------------------------------------------

create table public.wa_spend_ledger (
  id uuid primary key default gen_random_uuid(),
  -- The outbox row this message came from: one reservation per message, however often retried.
  outbox_id uuid not null unique,
  month_start date not null check (extract(day from month_start) = 1),
  category text not null check (category in ('marketing', 'utility', 'authentication', 'service')),
  estimated_usd_micro bigint not null check (estimated_usd_micro >= 0),
  status text not null default 'reserved' check (status in ('reserved', 'settled', 'released')),
  created_at timestamptz not null default now(),
  settled_at timestamptz
);

create index wa_spend_ledger_month_idx on public.wa_spend_ledger (month_start, category, status);

create table public.wa_spend_alerts (
  month_start date not null,
  kind text not null check (kind in ('budget_alert', 'budget_reached', 'emergency', 'mismatch')),
  created_at timestamptz not null default now(),
  primary key (month_start, kind)
);

create table public.wa_billing_imports (
  id uuid primary key default gen_random_uuid(),
  month_start date not null check (extract(day from month_start) = 1),
  billed_usd_micro bigint not null check (billed_usd_micro >= 0),
  estimated_usd_micro bigint not null check (estimated_usd_micro >= 0),
  imported_by uuid not null,
  imported_at timestamptz not null default now()
);

create index wa_billing_imports_month_idx on public.wa_billing_imports (month_start, imported_at desc);

-- Take the estimated cost BEFORE the message is sent. All reservations of a month queue on one
-- lock, so two senders near a cap can never both pass. Outstanding reservations count.
-- p_essential: order-critical and sign-in messages, stopped only by the emergency cap.
create function public.wa_reserve_spend(
  p_outbox_id uuid,
  p_category text,
  p_essential boolean,
  p_now timestamptz default now()
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_month date := date_trunc('month', p_now at time zone 'Africa/Lusaka')::date;
  v_cost bigint;
  v_total bigint;
  v_marketing bigint;
  v_services bigint;
  v_cap bigint;
  v_marketing_cap bigint;
  v_free bigint;
  v_alert_pct bigint;
  v_emergency_pct bigint;
  v_existing public.wa_spend_ledger;
  v_blocked text;
  v_alerts text[] := '{}';
  v_kind text;
begin
  if p_category not in ('marketing', 'utility', 'authentication', 'service') then
    raise exception 'unknown WhatsApp spend category' using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtextextended('wa_spend:' || v_month::text, 0));

  select * into v_existing from public.wa_spend_ledger where outbox_id = p_outbox_id;
  if found and v_existing.status <> 'released' then
    return jsonb_build_object('allowed', true, 'reason', 'already_reserved', 'alerts', '[]'::jsonb);
  end if;

  -- A missing or malformed setting falls back to the approved figure, never to "no limit".
  v_cap := public.wa_config_bigint('wa_cap_total_usd_micro', 60000000);
  v_marketing_cap := public.wa_config_bigint('wa_cap_marketing_usd_micro', 15000000);
  v_free := public.wa_config_bigint('wa_service_free_monthly', 1000);
  v_alert_pct := public.wa_config_bigint('wa_budget_alert_pct', 80);
  v_emergency_pct := public.wa_config_bigint('wa_emergency_cap_pct', 125);
  v_cost := public.wa_config_bigint(
    'wa_rate_' || p_category || '_usd_micro',
    case p_category when 'marketing' then 22500 else 4000 end
  );

  select coalesce(sum(l.estimated_usd_micro), 0),
         coalesce(sum(l.estimated_usd_micro) filter (where l.category = 'marketing'), 0),
         count(*) filter (where l.category = 'service')
    into v_total, v_marketing, v_services
    from public.wa_spend_ledger l
   where l.month_start = v_month and l.status <> 'released';

  if p_category = 'service' and v_services < v_free then
    v_cost := 0;
  end if;

  if p_category = 'marketing' and v_marketing + v_cost > v_marketing_cap then
    v_blocked := 'marketing_cap';
  elsif (p_category = 'marketing' or p_essential is not true) and v_cost > 0 and v_total + v_cost > v_cap then
    v_blocked := 'budget_reached';
  elsif v_cost > 0 and v_total + v_cost > v_cap * v_emergency_pct / 100 then
    v_blocked := 'emergency_cap';
  end if;

  if v_blocked is null then
    insert into public.wa_spend_ledger as l (outbox_id, month_start, category, estimated_usd_micro)
    values (p_outbox_id, v_month, p_category, v_cost)
    on conflict (outbox_id) do update set
      month_start = excluded.month_start, category = excluded.category,
      estimated_usd_micro = excluded.estimated_usd_micro, status = 'reserved', settled_at = null
    where l.status = 'released';
    v_total := v_total + v_cost;
  end if;

  -- Each alert is raised once a month: only the insert that creates the row reports it.
  foreach v_kind in array array['budget_alert', 'budget_reached', 'emergency'] loop
    if (v_kind = 'budget_alert' and v_total * 100 >= v_cap * v_alert_pct)
       or (v_kind = 'budget_reached' and (v_total >= v_cap or v_blocked in ('budget_reached', 'emergency_cap')))
       or (v_kind = 'emergency' and v_blocked = 'emergency_cap') then
      insert into public.wa_spend_alerts (month_start, kind) values (v_month, v_kind)
      on conflict do nothing;
      if found then
        v_alerts := v_alerts || v_kind;
      end if;
    end if;
  end loop;

  return jsonb_build_object(
    'allowed', v_blocked is null,
    'reason', coalesce(v_blocked, 'reserved'),
    'month_start', v_month,
    'total_usd_micro', v_total,
    'alerts', to_jsonb(v_alerts)
  );
end;
$$;

-- Integer setting, or the given default when it is missing, not a whole number, or negative.
create function public.wa_config_bigint(p_name text, p_default bigint)
returns bigint
language sql
stable
security invoker
set search_path = ''
as $$
  select coalesce(
    (select case when (c.value #>> '{}') ~ '^[0-9]{1,15}$' then (c.value #>> '{}')::bigint end
       from public.platform_config c where c.key = p_name),
    p_default
  );
$$;

-- Meta said what happened: delivered keeps the cost, failed gives it back. A late "failed" after
-- "delivered" changes nothing, and a late "delivered" after "failed" counts the cost again.
-- Not knowing (null) changes nothing either: the cost stays reserved.
create function public.wa_settle_spend(p_outbox_id uuid, p_delivered boolean)
returns boolean
language sql
security invoker
set search_path = ''
as $$
  with changed as (
    update public.wa_spend_ledger
       set status = case when p_delivered then 'settled' else 'released' end,
           settled_at = now()
     where outbox_id = p_outbox_id
       and p_delivered is not null
       and status <> 'settled'
       and status <> case when p_delivered then 'settled' else 'released' end
    returning 1
  )
  select exists (select 1 from changed);
$$;

-- 7. Housekeeping ---------------------------------------------------------------------------

-- Daily tidy-up: used buttons, ended sessions, tickets 90 days after they were closed (or opened,
-- if nobody closed them), events after a year.
create function public.wa_engine_purge(p_now timestamptz default now())
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_sessions integer;
  v_confirmations integer;
  v_handoffs integer;
  v_events integer;
begin
  delete from public.wa_confirmations where expires_at < p_now - interval '1 day';
  get diagnostics v_confirmations = row_count;
  delete from public.wa_sessions where last_inbound_at < p_now - interval '7 days';
  get diagnostics v_sessions = row_count;
  delete from public.wa_handoffs where coalesce(closed_at, opened_at) < p_now - interval '90 days';
  get diagnostics v_handoffs = row_count;
  delete from public.wa_events where received_at < p_now - interval '365 days';
  get diagnostics v_events = row_count;
  return jsonb_build_object('sessions', v_sessions, 'confirmations', v_confirmations,
                            'handoffs', v_handoffs, 'events', v_events);
end;
$$;

-- 8. A changed number, owner or shop status ends the conversation at once -------------------
-- Two changes at once must not block each other, so rows are always locked in one order: the
-- bound number, then confirmations, then sessions. Triggers on one table run in name order. The
-- "zz" in two names below makes them run after whatsapp_numbers_*, which locks the number.

create or replace function private.wa_engine_on_phone_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_old text := '+' || regexp_replace(coalesce(old.phone, ''), '\D', '', 'g');
  v_new text := '+' || regexp_replace(coalesce(new.phone, ''), '\D', '', 'g');
  -- An admin may use a number that is not the one on their profile.
  v_phones text[] := array[v_old, v_new] || array(
    select s.phone from public.wa_sessions s where s.profile_id = new.id
    union
    select a.phone from public.admin_whatsapp_allowlist a where a.profile_id = new.id
  );
begin
  delete from public.wa_confirmations where phone = any (v_phones);
  delete from public.wa_sessions where profile_id = new.id or phone = any (v_phones);
  update public.admin_whatsapp_allowlist set revoked_at = now()
   where profile_id = new.id and revoked_at is null;
  if new.phone is null or new.deleted_at is not null then
    -- The account or its number is gone: remove what still holds a number of theirs.
    delete from public.admin_whatsapp_allowlist where profile_id = new.id;
    delete from public.wa_handoffs
     where profile_id = new.id or (profile_id is null and phone = any (v_phones));
  else
    -- Keep tickets from the old number with the account, so deleting it later removes them too.
    update public.wa_handoffs set profile_id = new.id where profile_id is null and phone = v_old;
  end if;
  return new;
end;
$$;

create or replace function private.wa_engine_on_vendor_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  -- A session may not name the shop yet, so its bound number counts too.
  v_phones text[] := array(
    select n.phone from public.whatsapp_vendor_numbers n
     where n.vendor_id = new.id and n.revoked_at is null
    union
    select s.phone from public.wa_sessions s where s.vendor_id = new.id
  );
begin
  delete from public.wa_confirmations where phone = any (v_phones);
  delete from public.wa_sessions where vendor_id = new.id or phone = any (v_phones);
  return new;
end;
$$;

create or replace function private.wa_engine_on_binding_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  delete from public.wa_confirmations where phone = old.phone;
  delete from public.wa_sessions where phone = old.phone or vendor_id = old.vendor_id;
  return coalesce(new, old);
end;
$$;

revoke all on function private.wa_engine_on_phone_change() from public, anon, authenticated;
revoke all on function private.wa_engine_on_vendor_change() from public, anon, authenticated;
revoke all on function private.wa_engine_on_binding_change() from public, anon, authenticated;

create trigger whatsapp_zz_engine_phone_change
  after update of phone, deleted_at on public.profiles
  for each row
  when (old.phone is distinct from new.phone
        or (old.deleted_at is null and new.deleted_at is not null))
  execute function private.wa_engine_on_phone_change();

create trigger whatsapp_zz_engine_vendor_change
  after update of owner_user_id, status, kyc_tier on public.vendors
  for each row
  when (old.owner_user_id is distinct from new.owner_user_id
        or old.status is distinct from new.status
        or old.kyc_tier is distinct from new.kyc_tier)
  execute function private.wa_engine_on_vendor_change();

create trigger wa_engine_binding_change
  after update of revoked_at or delete on public.whatsapp_vendor_numbers
  for each row execute function private.wa_engine_on_binding_change();

-- 9. Access: the API's service role only ----------------------------------------------------

do $$
declare
  v_table text;
begin
  foreach v_table in array array[
    'wa_sessions', 'wa_events', 'admin_whatsapp_allowlist', 'wa_confirmations', 'wa_handoffs',
    'wa_handoff_replies', 'wa_spend_ledger', 'wa_spend_alerts', 'wa_billing_imports'
  ] loop
    execute format('alter table public.%I enable row level security', v_table);
    execute format('alter table public.%I force row level security', v_table);
    execute format('revoke all on table public.%I from public, anon, authenticated', v_table);
    execute format('grant select, insert, update, delete on table public.%I to service_role', v_table);
  end loop;
end;
$$;

revoke all on function public.wa_open_event(text, text, text, timestamptz) from public, anon, authenticated;
revoke all on function public.wa_open_handoff(text, uuid, text, timestamptz) from public, anon, authenticated;
revoke all on function public.wa_reserve_spend(uuid, text, boolean, timestamptz) from public, anon, authenticated;
revoke all on function public.wa_config_bigint(text, bigint) from public, anon, authenticated;
revoke all on function public.wa_settle_spend(uuid, boolean) from public, anon, authenticated;
revoke all on function public.wa_engine_purge(timestamptz) from public, anon, authenticated;
grant execute on function public.wa_open_event(text, text, text, timestamptz) to service_role;
grant execute on function public.wa_open_handoff(text, uuid, text, timestamptz) to service_role;
grant execute on function public.wa_reserve_spend(uuid, text, boolean, timestamptz) to service_role;
grant execute on function public.wa_config_bigint(text, bigint) to service_role;
grant execute on function public.wa_settle_spend(uuid, boolean) to service_role;
grant execute on function public.wa_engine_purge(timestamptz) to service_role;

-- 10. Rate scopes: manifest + constraint rebuilt from the FULL manifest ---------------------

insert into private.rate_counter_scope_manifest (scope) values
  ('whatsapp_engine_minute'), ('whatsapp_engine_day'),
  ('whatsapp_unknown_reply'), ('whatsapp_track_lookup')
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
