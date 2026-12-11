-- Pilot decision A (King, 11 Dec 2026): while SMS codes are off, cash on delivery is offered
-- to a signed-in account that typed a contact phone at checkout (no SMS confirmation).
-- This replaces the 3 Dec "COD needs a verified phone" rule ONLY while this flag is ON.
-- Turn it OFF when SMS is live: the verified-phone rule applies again, no deploy needed.
--
-- Needs `checkout_unverified_contact_phone` ON as well (that is what stores the typed number).
-- COD cap (cod_cap_ngwee, K500) and the pilot K1,000 per-checkout cap are unchanged.
-- Default OFF; King flips it in admin (Config -> Feature flags).
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag = 'cod_unverified_contact_phone';

insert into public.feature_flags (flag, enabled, description) values
  ('cod_unverified_contact_phone', false,
   'Pilot only: cash on delivery also for signed-in accounts with a typed (unverified) contact phone; the shop or rider calls before dispatch. OFF = COD needs an SMS-verified phone.')
on conflict (flag) do nothing;
