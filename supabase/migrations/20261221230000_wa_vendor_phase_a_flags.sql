-- Vendor WhatsApp Phase A switches. All default OFF. Missing row also means off
-- in the API. Reversible:
--   delete from public.feature_flags where flag in (
--     'wa_vendor_menu', 'wa_vendor_add_product', 'wa_vendor_shop', 'wa_vendor_stock'
--   );

insert into public.feature_flags (flag, enabled, description) values
  (
    'wa_vendor_menu',
    false,
    'Vendor WhatsApp hi menu: list orders, accept, and mark ready. Default off.'
  ),
  (
    'wa_vendor_add_product',
    false,
    'Vendor WhatsApp draft listing from a name and price. Default off.'
  ),
  (
    'wa_vendor_shop',
    false,
    'Vendor WhatsApp shop hours and landmark. Default off.'
  ),
  (
    'wa_vendor_stock',
    false,
    'Vendor WhatsApp stock plus and minus. Default off.'
  )
on conflict (flag) do nothing;
