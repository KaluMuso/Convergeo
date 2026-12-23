-- Inbound WhatsApp messages (Cloud API webhook). Also the admin support inbox queue:
-- rows with status 'open' are messages a person must answer. Written only by the API
-- (service role) when the DB flag 'whatsapp_inbound' is ON (missing flag row = OFF).
--
-- Also adds profiles.whatsapp_stop_at: the time of the person's latest STOP, written by the
-- API in the SAME update that switches their WhatsApp preferences off, so a STOP and its
-- ordering are one atomic write. A later START only applies when it is newer than this, even
-- if the STOP's ledger row could not be written. Server-controlled like whatsapp_opt_in_at.
--
-- Additive. Reversible:
--   drop table public.whatsapp_inbound_messages;
--   alter table public.profiles drop column if exists whatsapp_stop_at;
--   -- and re-apply the 20261212000000 definition of guard_profile_owner_update().

create table if not exists public.whatsapp_inbound_messages (
  id uuid primary key default gen_random_uuid(),
  wa_message_id text not null unique,
  from_phone text not null,
  profile_id uuid references public.profiles (id) on delete set null,
  message_type text not null default 'text',
  body text check (body is null or char_length(body) <= 2000),
  intent text not null default 'other' check (intent in ('order_status', 'other')),
  status text not null default 'open' check (status in ('open', 'auto_replied', 'resolved')),
  received_at timestamptz not null default timezone('utc', now()),
  auto_replied_at timestamptz,
  resolved_at timestamptz,
  resolved_by uuid references auth.users (id) on delete set null
);

create index if not exists whatsapp_inbound_messages_open_idx
  on public.whatsapp_inbound_messages (received_at desc)
  where status = 'open';

alter table public.whatsapp_inbound_messages enable row level security;
-- No policies: customers, vendors and anon can never read these. Admin reads go through
-- the API with the service role.
revoke all on table public.whatsapp_inbound_messages from anon, authenticated;
grant select, insert, update, delete on table public.whatsapp_inbound_messages to service_role;

alter table public.profiles
  add column if not exists whatsapp_stop_at timestamptz;

comment on column public.profiles.whatsapp_stop_at is
  'When the user last sent STOP on WhatsApp (server-written only). A START only re-subscribes when newer than this.';

create or replace function public.guard_profile_owner_update()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  jwt_role text := coalesce(auth.jwt() ->> 'role', '');
begin
  if session_user in ('postgres', 'supabase_admin') then
    return new;
  end if;

  if jwt_role = 'service_role' or public.has_role('admin') then
    return new;
  end if;

  if new.id is distinct from old.id
    or new.deleted_at is distinct from old.deleted_at then
    raise exception 'profile id and deleted_at are server-controlled';
  end if;

  if new.phone is distinct from old.phone then
    raise exception 'profile phone is server-controlled (verified by SMS code)';
  end if;

  if new.whatsapp_opt_in_at is distinct from old.whatsapp_opt_in_at then
    raise exception 'profile whatsapp_opt_in_at is server-controlled (set by the API)';
  end if;

  if new.whatsapp_stop_at is distinct from old.whatsapp_stop_at then
    raise exception 'profile whatsapp_stop_at is server-controlled (set by the API)';
  end if;

  return new;
end;
$$;
