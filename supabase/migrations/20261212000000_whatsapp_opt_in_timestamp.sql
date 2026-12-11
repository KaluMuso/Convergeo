-- WhatsApp opt-in evidence: when did this person tick the WhatsApp box?
--
-- Meta requires opt-in before we message a customer on WhatsApp. Until now only
-- profiles.notif_prefs.whatsapp existed, and an unset value counted as "yes", with no
-- record of when or whether the person agreed. NULL here = never opted in.
-- The API (service role) writes the timestamp when the box is ticked (sign-up,
-- checkout, Account -> Preferences) or when the person replies START, and clears it
-- on untick or STOP.
--
-- Consent evidence must not be forgeable: profiles_owner_update lets an owner PATCH
-- their own row via PostgREST, so guard_profile_owner_update() now rejects writes to
-- whatsapp_opt_in_at from the owner's own session (same pattern as 20261201140000 for
-- profiles.phone). The service role (the API), admins and the postgres/supabase_admin
-- sessions are exempt, as they already are for every other guarded column.
--
-- The dispatcher only enforces the opt-in once feature_flags.whatsapp_opt_in_required
-- is turned on (inserted OFF), because every existing profile starts as NULL.
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag = 'whatsapp_opt_in_required';
--   alter table public.profiles drop column if exists whatsapp_opt_in_at;
--   -- and re-apply the 20261201140000 definition of guard_profile_owner_update().

alter table public.profiles
  add column if not exists whatsapp_opt_in_at timestamptz;

comment on column public.profiles.whatsapp_opt_in_at is
  'When the user opted in to WhatsApp messages (server-written only). NULL = no opt-in; with whatsapp_opt_in_required on, WhatsApp is skipped and SMS/email used.';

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

  return new;
end;
$$;

-- create or replace keeps the existing trigger and the grants from 0050.

insert into public.feature_flags (flag, enabled, description) values
  ('whatsapp_opt_in_required', false,
   'ON = WhatsApp is only used for people with a recorded opt-in (profiles.whatsapp_opt_in_at); others get SMS/email. OFF = previous behaviour. Turn on after the sign-up/checkout tick boxes ship.')
on conflict (flag) do nothing;
