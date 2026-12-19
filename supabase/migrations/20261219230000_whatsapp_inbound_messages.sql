-- Inbound WhatsApp messages (Cloud API webhook). Also the admin support inbox queue:
-- rows with status 'open' are messages a person must answer. Written only by the API
-- (service role) when the DB flag 'whatsapp_inbound' is ON (missing flag row = OFF).
--
-- Additive. Reversible: drop table public.whatsapp_inbound_messages;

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
