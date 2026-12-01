-- B7: the pickup PIN (and QR token) must not be stored in notification_outbox.
-- New rows carry `pickup_pin_ref = {order_id, version}`; the dispatcher derives the
-- PIN in memory at send time (services/pickup/notify.py). This one-off data scrub
-- cleans rows written before that change.
--
-- * Rows still `pending`: swapped to a reference to the order's current token
--   version, so they can still be delivered (the dispatcher refuses to send if the
--   token was re-issued or the order is no longer `ready`).
-- * Rows already `sent`/`failed`: PIN and QR token are simply removed.
-- * `pickup_details` ("PIN 123456") is replaced with a non-secret placeholder.
--
-- Not reversible by design: the old plaintext values are deliberately destroyed.
-- Additive-only otherwise (data change only, no schema change).

update public.notification_outbox o
set payload =
  (o.payload - 'pickup_pin' - 'pickup_qr_token')
  || case
       when o.payload ->> 'pickup_details' ~ '^PIN [0-9]{4,8}$'
         then jsonb_build_object(
                'pickup_details',
                'Your pickup PIN is in your Vergeo5 order page.'
              )
       else '{}'::jsonb
     end
  || coalesce(
       (
         select jsonb_build_object(
                  'pickup_pin_ref',
                  jsonb_build_object(
                    'order_id', ord.id::text,
                    'version', ord.pickup_token_version
                  )
                )
         from public.orders ord
         where o.status = 'pending'
           and o.payload ? 'pickup_pin'
           and ord.id::text = o.payload ->> 'order_id'
           and ord.pickup_token_version >= 1
       ),
       '{}'::jsonb
     )
where o.payload ? 'pickup_pin'
   or o.payload ? 'pickup_qr_token'
   or o.payload ->> 'pickup_details' ~ '^PIN [0-9]{4,8}$';
