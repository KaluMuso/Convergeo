-- QA1-005 follow-up: profiles.phone is verified-only.
--
-- profiles_owner_update lets an owner PATCH their own row via PostgREST, and the
-- guard only blocked id/deleted_at. A user could therefore write any phone
-- number into profiles.phone (read by checkout, refund payouts and
-- notifications). Owners may no longer change it; the API (service_role) writes
-- it only from the phone Supabase Auth has confirmed by SMS OTP.
--
-- Reversible: re-apply the 0002_identity_vendors.sql definition of
-- guard_profile_owner_update() to restore the old behaviour.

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

  return new;
end;
$$;

-- create or replace keeps the existing trigger and the grants from 0050.
