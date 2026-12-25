-- Wholesale buyer surface (King, 20 Dec 2026): flag-gated supplies browse + wholesale
-- tier pricing in the EXISTING cart/checkout for verified business buyers.
-- Seeded OFF. API semantics: fail closed (missing row or read error = OFF).
--
-- Rollback:
--   delete from public.feature_flags where flag = 'wholesale_buyer';

insert into public.feature_flags (flag, enabled, description) values
  ('wholesale_buyer', false,
   'Supplies (wholesale) pages and tier/MOQ pricing in cart and checkout for verified business buyers.')
on conflict (flag) do nothing;
