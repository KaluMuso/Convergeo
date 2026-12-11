-- Vertical experiences (slice V7): feature flags for the v2 shell and vertical rollouts.
-- Seeded default OFF; the API and storefront fail closed when a row is missing or unreadable.
-- Flip in admin (Config -> Feature flags).
--
-- GET /public/config/storefront exposes these booleans alongside services_live / events_live.
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags
--   where flag in (
--     'vertical_shell_v2',
--     'booking_slots_live',
--     'classifieds_live',
--     'supplies_calculator'
--   );
-- (with the rows gone the API treats each flag as OFF.)

insert into public.feature_flags (flag, enabled, description) values
  (
    'vertical_shell_v2',
    false,
    'Customer vertical shell v2 (shared chrome and tab layout). OFF = legacy shell.'
  ),
  (
    'booking_slots_live',
    false,
    'Service booking with live slot picker and availability. OFF = no slot booking.'
  ),
  (
    'classifieds_live',
    false,
    'Classifieds vertical browse and post flows. OFF = coming soon.'
  ),
  (
    'supplies_calculator',
    false,
    'Supplies quantity and tier calculator on supplies journeys. OFF = hidden.'
  )
on conflict (flag) do nothing;