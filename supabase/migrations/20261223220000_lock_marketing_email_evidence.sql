-- Lock the "Send me offers" consent record against customer self-edits (issue #1971).
--
-- PR #1965 stores the choice in profiles.notif_prefs as marketing_email, with the time
-- (marketing_email_opt_in_at) and where it was given (marketing_email_opt_in_source). The
-- API writes all three with the service role, but profiles_owner_update lets a customer
-- PATCH their own row through PostgREST, so their own session could set or forge them.
-- guard_profile_owner_update() now rejects an owner session that changes any of those
-- three keys inside notif_prefs. The service role (the API), admins and the
-- postgres/supabase_admin sessions stay exempt, as for phone and whatsapp_opt_in_at.
-- Every other notif_prefs key (channel switches, onboarding) stays owner-writable.
--
-- This builds on the guard as left by 20261222170000_whatsapp_inbound_messages.sql
-- (id/deleted_at, phone, whatsapp_opt_in_at, whatsapp_stop_at); nothing there is dropped.
--
-- Additive (replaces one function body; trigger and grants are kept). Reversible:
--   re-apply the guard_profile_owner_update() definition from
--   20261222170000_whatsapp_inbound_messages.sql.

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

  if (new.notif_prefs -> 'marketing_email') is distinct from (old.notif_prefs -> 'marketing_email')
    or (new.notif_prefs -> 'marketing_email_opt_in_at')
      is distinct from (old.notif_prefs -> 'marketing_email_opt_in_at')
    or (new.notif_prefs -> 'marketing_email_opt_in_source')
      is distinct from (old.notif_prefs -> 'marketing_email_opt_in_source') then
    raise exception 'marketing email consent (marketing_email*) is server-controlled (set by the API)';
  end if;

  return new;
end;
$$;

-- create or replace keeps the existing trigger and the grants from 0050.
