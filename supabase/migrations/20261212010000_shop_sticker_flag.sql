-- Shop window sticker (QR to the shop page): feature flag row, default OFF.
-- The admin flag endpoint only UPDATEs an existing row, so the row must exist for King to flip it.
--
-- Additive only. Down (manual):
--   delete from public.feature_flags where flag = 'shop_sticker_qr';

insert into public.feature_flags (flag, enabled)
values ('shop_sticker_qr', false)
on conflict (flag) do nothing;
