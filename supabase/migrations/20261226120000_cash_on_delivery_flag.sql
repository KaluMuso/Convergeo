-- One switch for NEW cash on delivery orders, created OFF.
--
-- Until now cash on delivery was offered whenever the buyer had a confirmed phone and the total
-- was within the cash limit; nothing could switch it off. The API reads this flag where the
-- payment methods are listed, when the buyer picks one, and again when the order is created.
-- A missing row or an unreadable table means OFF, so the API is safe before this migration.
-- Orders already placed are not affected: delivery, cash collection, cancelling and returns
-- never read it.
--
-- Additive and idempotent. Reversible (the API then keeps cash off):
--   delete from public.feature_flags where flag = 'cash_on_delivery';

insert into public.feature_flags (flag, enabled, description) values
  ('cash_on_delivery', false,
   'Cash on delivery for new orders. OFF = buyers can only pay with Mobile Money or card. Orders already placed carry on. The phone and cash limit rules still apply when it is ON.')
on conflict (flag) do nothing;
