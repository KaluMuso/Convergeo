-- Pilot hide flags (King, Dec 2026): flip OFF in admin to hide non-pilot surfaces without a deploy.
-- All seven seed enabled=true so nothing changes until King turns a flag OFF on prod.
-- API semantics for these flags only: missing row or read error ⇒ ENABLED (logged); OFF ⇒ 404 feature_disabled.
-- Web reads the same booleans from GET /public/config/pilot-hide (fail-open when the API is unreachable).
--
-- Additive and idempotent. Reversible:
--   delete from public.feature_flags where flag in (
--     'wishlist', 'vendor_imports', 'business_buyers', 'vendor_collections',
--     'vendor_bulk_price', 'ads_flash_deals', 'ask_vergeo'
--   );

insert into public.feature_flags (flag, enabled, description) values
  ('wishlist', true, 'Customer saved items (wishlist) API and nav entry points.'),
  ('vendor_imports', true, 'Vendor CSV listing import and sourcing import-request lanes.'),
  ('business_buyers', true, 'Verified business buyer application and status API.'),
  ('vendor_collections', true, 'Vendor storefront collections CRUD API.'),
  ('vendor_bulk_price', true, 'Vendor bulk price preview/apply API.'),
  ('ads_flash_deals', true, 'Customer flash deals rail (GET /deals) and flash_deal merch slots.'),
  ('ask_vergeo', true, 'Ask Vergeo AI search (API, FAB, and /ask page).')
on conflict (flag) do nothing;