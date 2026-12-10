-- WhatsApp Cloud API inbound support inbox (feature flag whatsapp_inbound_inbox, default OFF).
--
-- Stores customer text messages that arrive on the official Meta webhook (Lane 1).
-- Admin reads and replies via the API only; Postgres is service-role only (RLS on,
-- no authenticated policies) so customers and vendors cannot read the table directly.
--
-- Reversible: drop table + delete flag/config rows + rate scope.

insert into public.feature_flags (flag, enabled, description) values
  (
    'whatsapp_inbound_inbox',
    false,
    'Persist inbound WhatsApp customer texts for the admin support inbox. Default OFF — '
    'when disabled the webhook behaviour is unchanged (log-only).'
  )
on conflict (flag) do nothing;

insert into public.platform_config (key, value, description) values
  (
    'whatsapp_inbound_alert_email',
    '""'::jsonb,
    'Founder/support address for email alerts when a new inbound WhatsApp message is stored. '
    'Value is a JSON string (email address). Set via admin/platform_config or env at deploy. '
    'No message body is ever included in the alert.'
  ),
  (
    'whatsapp_inbound_admin_inbox_url',
    '"https://admin.vergeo5.com/en/support/whatsapp"'::jsonb,
    'Link inserted into inbound WhatsApp alert emails (admin inbox page). JSON string URL.'
  )
on conflict (key) do nothing;

create table public.whatsapp_inbound_messages (
  id uuid primary key default gen_random_uuid(),
  wa_message_id text not null,
  peer_phone text not null,
  direction text not null check (direction in ('inbound', 'outbound')),
  body_text text not null check (char_length(btrim(body_text)) between 1 and 4096),
  read_at timestamptz,
  admin_actor_id uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default timezone('utc', now()),
  constraint whatsapp_inbound_messages_wa_message_id_key unique (wa_message_id)
);

comment on table public.whatsapp_inbound_messages is
  'Official WhatsApp Cloud API inbound/outbound support thread messages. '
  'Service-role API only; dedupe on wa_message_id for webhook idempotency.';

create index whatsapp_inbound_messages_peer_created_idx
  on public.whatsapp_inbound_messages (peer_phone, created_at desc);

create index whatsapp_inbound_messages_unread_idx
  on public.whatsapp_inbound_messages (peer_phone)
  where direction = 'inbound' and read_at is null;

alter table public.whatsapp_inbound_messages enable row level security;
alter table public.whatsapp_inbound_messages force row level security;

revoke all on public.whatsapp_inbound_messages from public, anon, authenticated;
grant select, insert, update on public.whatsapp_inbound_messages to service_role;

insert into private.rate_counter_scope_manifest (scope) values
  ('whatsapp_inbound_admin_reply')
on conflict (scope) do nothing;

-- DOWN (manual):
-- delete from private.rate_counter_scope_manifest where scope = 'whatsapp_inbound_admin_reply';
-- drop table if exists public.whatsapp_inbound_messages;
-- delete from public.platform_config where key in (
--   'whatsapp_inbound_alert_email', 'whatsapp_inbound_admin_inbox_url'
-- );
-- delete from public.feature_flags where flag = 'whatsapp_inbound_inbox';