-- Safeguards for vendor commands sent over WhatsApp. Additive only.
-- 1. A vendor number works only after an admin binds it, and stops working when
--    the owner's verified phone or the shop's owner changes.
-- 2. A change asked for in chat waits here until the vendor confirms it.
-- 3. A per-phone rate scope for inbound vendor messages.
-- Both tables are service-role only: no client grants, no client policies.
-- Rollback: drop the two triggers, the two private functions and the two tables.
-- The rate scope row can stay.

create table public.whatsapp_vendor_numbers (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  phone text not null check (phone ~ '^\+[1-9][0-9]{7,14}$'),
  bound_by uuid not null,
  bound_at timestamptz not null default now(),
  revoked_at timestamptz,
  revoked_reason text check (
    revoked_reason in ('phone_changed', 'owner_changed', 'replaced', 'admin_removed')
  )
);

create index whatsapp_vendor_numbers_vendor_idx
  on public.whatsapp_vendor_numbers (vendor_id);
create unique index whatsapp_vendor_numbers_live_vendor_uidx
  on public.whatsapp_vendor_numbers (vendor_id) where revoked_at is null;
create unique index whatsapp_vendor_numbers_live_phone_uidx
  on public.whatsapp_vendor_numbers (phone) where revoked_at is null;

create table public.whatsapp_pending_actions (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  phone text not null,
  source_message_id text not null unique,
  code text not null check (code ~ '^[0-9]{4}$'),
  action text not null,
  params jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  consumed_at timestamptz
);

create index whatsapp_pending_actions_live_idx
  on public.whatsapp_pending_actions (vendor_id, phone) where consumed_at is null;
create index whatsapp_pending_actions_vendor_idx
  on public.whatsapp_pending_actions (vendor_id);

alter table public.whatsapp_vendor_numbers enable row level security;
alter table public.whatsapp_vendor_numbers force row level security;
alter table public.whatsapp_pending_actions enable row level security;
alter table public.whatsapp_pending_actions force row level security;

revoke all on table public.whatsapp_vendor_numbers from public, anon, authenticated;
revoke all on table public.whatsapp_pending_actions from public, anon, authenticated;
grant select, insert, update, delete on table public.whatsapp_vendor_numbers to service_role;
grant select, insert, update, delete on table public.whatsapp_pending_actions to service_role;

-- A removed phone (account deletion) erases the rows; a changed phone revokes.
create or replace function private.whatsapp_numbers_on_phone_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.phone is null then
    delete from public.whatsapp_vendor_numbers n
     using public.vendors v
     where v.id = n.vendor_id and v.owner_user_id = new.id;
  else
    update public.whatsapp_vendor_numbers n
       set revoked_at = now(), revoked_reason = 'phone_changed'
      from public.vendors v
     where v.id = n.vendor_id and v.owner_user_id = new.id and n.revoked_at is null;
  end if;
  delete from public.whatsapp_pending_actions p
   using public.vendors v
   where v.id = p.vendor_id and v.owner_user_id = new.id;
  return new;
end;
$$;

create or replace function private.whatsapp_numbers_on_owner_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.whatsapp_vendor_numbers
     set revoked_at = now(), revoked_reason = 'owner_changed'
   where vendor_id = new.id and revoked_at is null;
  delete from public.whatsapp_pending_actions where vendor_id = new.id;
  return new;
end;
$$;

revoke all on function private.whatsapp_numbers_on_phone_change() from public, anon, authenticated;
revoke all on function private.whatsapp_numbers_on_owner_change() from public, anon, authenticated;

create trigger whatsapp_numbers_phone_change
  after update of phone on public.profiles
  for each row
  when (old.phone is distinct from new.phone)
  execute function private.whatsapp_numbers_on_phone_change();

create trigger whatsapp_numbers_owner_change
  after update of owner_user_id on public.vendors
  for each row
  when (old.owner_user_id is distinct from new.owner_user_id)
  execute function private.whatsapp_numbers_on_owner_change();

-- Rate scope: manifest + constraint rebuilt from the FULL manifest.
insert into private.rate_counter_scope_manifest (scope) values ('whatsapp_vendor_inbound')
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
