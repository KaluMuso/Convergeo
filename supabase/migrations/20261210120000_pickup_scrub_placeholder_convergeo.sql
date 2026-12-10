-- Customer-facing copy: pickup outbox scrub placeholder uses Convergeo (brand wordmark pass).
-- Rows scrubbed before this migration may still carry the legacy Vergeo5 sentence; update in place.
-- Additive data-only; does not re-run PIN removal.

update public.notification_outbox
set payload = jsonb_set(
  payload,
  '{pickup_details}',
  to_jsonb('Your pickup PIN is in your Convergeo order page.'::text),
  true
)
where payload ->> 'pickup_details' = 'Your pickup PIN is in your Vergeo5 order page.';