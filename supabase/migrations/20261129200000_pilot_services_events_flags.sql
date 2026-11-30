-- Pilot gate: services and events stay "coming soon" (not bookable) until their
-- background jobs (service auto-confirm, RFQ expiry, event escrow release and refund
-- jobs) are running in production. Server-side enforcement lives in
-- services/api/app/services/pilot_gate.py; the storefront reads the same flags from
-- GET /public/config/storefront (services_live / events_live).
--
-- Flip in admin (Config -> Feature flags): `services_live`, `events_live`.
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag in ('services_live', 'events_live');
-- (with the rows gone the API fails closed, i.e. still "coming soon").

insert into public.feature_flags (flag, enabled, description) values
  ('services_live', false,
   'Services bookable: book / request-free / post a job / service RFQ. OFF = coming soon (pilot).'),
  ('events_live', false,
   'Event tickets purchasable: cart tickets and ticket checkout. OFF = coming soon (pilot).')
on conflict (flag) do nothing;
