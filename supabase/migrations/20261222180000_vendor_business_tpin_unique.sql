-- One ZRA TPIN per vendor business (King, 10 Dec). Follow-up to 20261210000000.
-- Partial unique index: only non-null TPINs must be unique. The vendor API pre-checks and
-- answers 409 (never revealing the holder); this index closes the race. Admin can clear or
-- reassign via PUT /admin/vendors/businesses/{id}/tpin.
-- If two businesses already hold the same TPIN the push fails loudly: clear one first.
-- Additive and reversible: drop index if exists public.vendor_businesses_tpin_key;
create unique index if not exists vendor_businesses_tpin_key
  on public.vendor_businesses (tpin)
  where tpin is not null;
