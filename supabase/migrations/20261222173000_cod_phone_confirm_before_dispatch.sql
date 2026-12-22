-- Batch R: ops must record a phone confirmation before dispatching COD orders.
--
-- Reversible:
--   drop trigger if exists orders_guard_cod_phone_confirm on public.orders;
--   drop function if exists public.guard_orders_cod_phone_confirm();
--   alter table public.orders
--     drop column if exists cod_phone_confirmed_at,
--     drop column if exists cod_phone_confirmed_by;

alter table public.orders
  add column if not exists cod_phone_confirmed_at timestamptz,
  add column if not exists cod_phone_confirmed_by uuid references auth.users (id);

comment on column public.orders.cod_phone_confirmed_at is
  'When ops confirmed the COD order with the customer by phone (pre-dispatch gate).';
comment on column public.orders.cod_phone_confirmed_by is
  'Admin user who recorded the COD phone confirmation.';

create or replace function public.guard_orders_cod_phone_confirm()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  if session_user in ('postgres', 'supabase_admin') then
    return new;
  end if;

  if coalesce(auth.role(), '') = 'service_role' then
    return new;
  end if;

  if new.cod_phone_confirmed_at is distinct from old.cod_phone_confirmed_at
     or new.cod_phone_confirmed_by is distinct from old.cod_phone_confirmed_by then
    raise exception 'cod phone confirmation is server-controlled (order %)', old.id
      using errcode = 'check_violation';
  end if;

  return new;
end;
$$;

revoke execute on function public.guard_orders_cod_phone_confirm() from public, anon, authenticated;
grant execute on function public.guard_orders_cod_phone_confirm() to service_role;

drop trigger if exists orders_guard_cod_phone_confirm on public.orders;
create trigger orders_guard_cod_phone_confirm
  before update on public.orders
  for each row
  execute function public.guard_orders_cod_phone_confirm();