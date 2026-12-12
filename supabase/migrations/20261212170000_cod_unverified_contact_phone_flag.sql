-- Pilot decision A (King, 11 Dec 2026): while SMS codes are off, cash on delivery is offered
-- to a signed-in account that typed a contact phone at checkout (no SMS confirmation).
-- This replaces the 3 Dec "COD needs a verified phone" rule ONLY while this flag is ON.
-- Turn it OFF when SMS is live: the verified-phone rule applies again, no deploy needed.
--
-- Needs `checkout_unverified_contact_phone` ON as well (that is what stores the typed number).
-- COD cap (cod_cap_ngwee, K500) and the pilot K1,000 per-checkout cap are unchanged.
-- Default OFF; King flips it in admin (Config -> Feature flags).
--
-- Also refreshes the description of checkout_unverified_contact_phone, which said COD always
-- needs a verified phone (no longer true while the flag above is ON).
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag = 'cod_unverified_contact_phone';
--   update public.feature_flags set description = 'Checkout accepts an unverified contact phone for email-only accounts (calls only; COD still needs a verified phone; refunds go to the paying Mobile Money number). OFF = verified phone required.' where flag = 'checkout_unverified_contact_phone';

insert into public.feature_flags (flag, enabled, description) values
  ('cod_unverified_contact_phone', false,
   'Pilot only: cash on delivery also for signed-in accounts with a typed (unverified) contact phone; the shop that owns the order sees that number on cash orders and calls before dispatch. OFF = COD needs an SMS-verified phone.')
on conflict (flag) do nothing;

update public.feature_flags
   set description = 'Checkout accepts an unverified contact phone for email-only accounts (calls only; refunds go to the paying Mobile Money number). Cash on delivery with that number also needs cod_unverified_contact_phone ON. OFF = verified phone required.'
 where flag = 'checkout_unverified_contact_phone';
