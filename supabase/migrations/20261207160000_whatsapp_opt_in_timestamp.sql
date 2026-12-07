-- WhatsApp opt-in evidence: when did this person tick the WhatsApp box?
--
-- Meta requires opt-in before we message a customer on WhatsApp. Until now only
-- profiles.notif_prefs.whatsapp existed, and an unset value counted as "yes", with no
-- record of when or whether the person agreed. NULL here = never opted in: the
-- notification dispatcher sends SMS or email instead. The API writes the timestamp
-- when the box is ticked (sign-up, checkout, Account -> Preferences) or when the
-- person replies START, and clears it on untick or STOP.
--
-- Additive and idempotent. Existing rows stay NULL (not opted in) on purpose.
-- Reversible:
--   alter table public.profiles drop column if exists whatsapp_opt_in_at;

alter table public.profiles
  add column if not exists whatsapp_opt_in_at timestamptz;

comment on column public.profiles.whatsapp_opt_in_at is
  'When the user opted in to WhatsApp messages. NULL = no opt-in; WhatsApp is skipped and SMS/email used.';
