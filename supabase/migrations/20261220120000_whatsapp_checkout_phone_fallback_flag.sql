-- King, 20 Dec 2026: email sign-ups have no SMS-confirmed phone while SMS codes are off.
-- While this flag is ON, order-status WhatsApp messages (a small allow-list of utility
-- templates: no marketing, no addresses) go to the contact phone the buyer typed at checkout
-- when the account has no confirmed profile phone. The review step shows the number so the
-- buyer can fix a typo. A confirmed profile phone always wins. Never used for SMS.
-- Default OFF; King flips it in admin (Config -> Feature flags).
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag = 'whatsapp_checkout_phone_fallback';

insert into public.feature_flags (flag, enabled, description) values
  ('whatsapp_checkout_phone_fallback', false,
   'Pilot: order-status WhatsApp updates (utility templates only) go to the unverified contact phone typed at checkout when the account has no SMS-confirmed phone. The review step shows the number. OFF = confirmed profile phone only.')
on conflict (flag) do nothing;
