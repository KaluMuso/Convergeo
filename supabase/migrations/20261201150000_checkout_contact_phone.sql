-- Pilot checkout: let a customer with no SMS-confirmed phone (email / Google sign-in)
-- give an UNVERIFIED contact number for pickup and delivery calls while SMS codes are
-- not live. The number lives only on the checkout group (written by the API with the
-- service role). It is never copied to profiles.phone and never used for refunds or
-- payouts; refunds go to the Mobile Money number that paid, or park for support.
--
-- Flag: `checkout_unverified_contact_phone` (default OFF; flip in admin, Config ->
-- Feature flags). OFF = a verified phone is required, exactly as before. Turn it OFF
-- again once an SMS provider is live.
--
-- Additive and idempotent. Reversible:
--   alter table public.checkout_groups drop column if exists contact_phone;
--   delete from public.feature_flags where flag = 'checkout_unverified_contact_phone';

alter table public.checkout_groups
  add column if not exists contact_phone text
  check (contact_phone is null or contact_phone ~ '^\+260[79][0-9]{8}$');

comment on column public.checkout_groups.contact_phone is
  'Unverified contact number for pickup/delivery calls (pilot flag checkout_unverified_contact_phone). Never a refund or payout destination.';

insert into public.feature_flags (flag, enabled, description) values
  ('checkout_unverified_contact_phone', false,
   'Checkout accepts an unverified contact phone for email-only accounts (calls only; COD still needs a verified phone; refunds go to the paying Mobile Money number). OFF = verified phone required.')
on conflict (flag) do nothing;
