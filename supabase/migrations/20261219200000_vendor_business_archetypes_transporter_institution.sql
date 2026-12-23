-- Business types: allow two more vendor operating archetypes, transporter and
-- institution, alongside the six from 20260812010000.
--
-- Additive: widens the check constraint only. Existing rows are unchanged and stay
-- valid. Nothing in the app offers these two values yet (the onboarding chooser is a
-- later, flag-gated change), so this is safe to apply ahead of the code.
--
-- Down (manual): move any transporter / institution rows back to null, then
--   alter table public.vendors drop constraint vendors_business_archetype_check;
--   alter table public.vendors add constraint vendors_business_archetype_check
--     check (business_archetype is null or business_archetype in (
--       'market_trader','registered_retailer','service_professional',
--       'manufacturer','importer_wholesaler','event_organiser'));

alter table public.vendors
  drop constraint if exists vendors_business_archetype_check;

alter table public.vendors
  add constraint vendors_business_archetype_check
  check (
    business_archetype is null
    or business_archetype in (
      'market_trader',
      'registered_retailer',
      'service_professional',
      'manufacturer',
      'importer_wholesaler',
      'event_organiser',
      'transporter',
      'institution'
    )
  );
