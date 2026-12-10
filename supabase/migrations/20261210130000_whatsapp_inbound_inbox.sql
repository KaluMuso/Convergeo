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
    '"https://admin.vergeo5.com/"'::jsonb,
    'Pinned link target for inbound WhatsApp alert emails (https://admin.vergeo5.com/). JSON string URL.'
  )
on conflict (key) do nothing;

create table public.whatsapp_inbound_messages (
  id uuid primary key default gen_random_uuid(),
  wa_message_id text not null,
  idempotency_key text,
  peer_phone text not null,
  direction text not null check (direction in ('inbound', 'outbound')),
  body_text text not null check (char_length(btrim(body_text)) between 1 and 4096),
  read_at timestamptz,
  admin_actor_id uuid references auth.users (id) on delete set null,
  send_status text,
  created_at timestamptz not null default timezone('utc', now()),
  constraint whatsapp_inbound_messages_wa_message_id_key unique (wa_message_id),
  constraint whatsapp_inbound_messages_idempotency_key_key unique (idempotency_key),
  constraint whatsapp_inbound_messages_idempotency_chk check (
    (direction = 'inbound' and idempotency_key is null)
    or (direction = 'outbound' and idempotency_key is not null)
  ),
  constraint whatsapp_inbound_messages_send_status_chk check (
    (direction = 'inbound' and send_status is null)
    or (direction = 'outbound' and send_status in ('pending', 'sent', 'failed'))
  )
);

comment on table public.whatsapp_inbound_messages is
  'Official WhatsApp Cloud API inbound/outbound support thread messages. '
  'Service-role API only; inbound dedupe on wa_message_id; outbound reply dedupe on idempotency_key.';

create index whatsapp_inbound_messages_peer_created_idx
  on public.whatsapp_inbound_messages (peer_phone, created_at desc);

create index whatsapp_inbound_messages_unread_idx
  on public.whatsapp_inbound_messages (peer_phone)
  where direction = 'inbound' and read_at is null;

create index whatsapp_inbound_messages_outbound_pending_idx
  on public.whatsapp_inbound_messages (idempotency_key)
  where direction = 'outbound' and send_status = 'pending';

alter table public.whatsapp_inbound_messages enable row level security;
alter table public.whatsapp_inbound_messages force row level security;

revoke all on public.whatsapp_inbound_messages from public, anon, authenticated;
grant select, insert, update on public.whatsapp_inbound_messages to service_role;

insert into private.rate_counter_scope_manifest (scope) values
  ('whatsapp_inbound_admin_reply')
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

create or replace function public.list_whatsapp_inbound_conversations(p_limit int default 50)
returns table (
  peer_phone text,
  last_message_at timestamptz,
  last_preview text,
  unread_count bigint
)
language sql
stable
security definer
set search_path = ''
as $$
  with latest as (
    select distinct on (m.peer_phone)
      m.peer_phone,
      m.body_text,
      m.created_at
    from public.whatsapp_inbound_messages m
    where m.direction = 'inbound'
       or (m.direction = 'outbound' and m.send_status = 'sent')
    order by m.peer_phone, m.created_at desc
  ),
  unread as (
    select m.peer_phone, count(*)::bigint as unread_count
    from public.whatsapp_inbound_messages m
    where m.direction = 'inbound'
      and m.read_at is null
    group by m.peer_phone
  )
  select
    l.peer_phone,
    l.created_at as last_message_at,
    left(l.body_text, 120) as last_preview,
    coalesce(u.unread_count, 0) as unread_count
  from latest l
  left join unread u on u.peer_phone = l.peer_phone
  order by l.created_at desc
  limit greatest(1, least(coalesce(p_limit, 50), 200));
$$;

revoke all on function public.list_whatsapp_inbound_conversations(int) from public, anon, authenticated;
grant execute on function public.list_whatsapp_inbound_conversations(int) to service_role;

-- DOWN (manual):
-- revoke execute on function public.list_whatsapp_inbound_conversations(int) from service_role;
-- drop function if exists public.list_whatsapp_inbound_conversations(int);
-- delete from private.rate_counter_scope_manifest where scope = 'whatsapp_inbound_admin_reply';
-- drop table if exists public.whatsapp_inbound_messages;
-- delete from public.platform_config where key in (
--   'whatsapp_inbound_alert_email', 'whatsapp_inbound_admin_inbox_url'
-- );
-- delete from public.feature_flags where flag = 'whatsapp_inbound_inbox';