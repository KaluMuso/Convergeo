insert into public.feature_flags (flag, enabled, description)
values (
  'cart_recheck_on_return',
  false,
  'Customer cart price/stock re-check when returning to tab (K1–K3)'
)
on conflict (flag) do nothing;