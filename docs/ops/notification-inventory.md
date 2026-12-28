# Notification inventory (email + in-app while SMS and WhatsApp are off)

Source of truth: `services/api/app/services/notifications/inventory.py`; guarded by
`services/api/tests/test_notification_inventory.py` (fails if a template is enqueued
without an entry, lacks email copy or an in-app row, or if a PIN reaches an email).

## How a notification reaches people now

1. Any code enqueues a row in `notification_outbox` (channel `whatsapp` by default).
2. The dispatcher writes the **in-app** row first (DB trigger for older templates,
   `write_in_app` for the rest), independent of any delivery channel.
3. `live_channels_from_env()` checks which channels have credentials. With WhatsApp and
   SMS off, `route_to_live_channel()` sends the row **straight to email** (Resend, senders
   `orders@` / `payments@` / `vendors@mail.vergeo5.com`, subject prefix `[Vergeo5 ...]`).
   When they are configured later, the old WhatsApp -> SMS -> email chain applies again.
4. Email addresses come from the auth user; vendor-only payloads resolve the shop owner.
5. An unconfigured SMS/email adapter now **fails** (it used to count as "sent" and the
   notification vanished). A missing or unknown email template is refused, never sent
   as a receipt.
6. **Pickup PIN**: the outbox stores only a reference. Email and in-app never carry the
   PIN; the email says to open My orders (signed in) where the PIN and QR code are shown.
   A stale reference (token re-issued, order no longer ready) still suppresses the send.

## Customer, transactional

| Template                 | Who      | When                                       | Email (stream) | In-app               | WhatsApp/SMS template |
| ------------------------ | -------- | ------------------------------------------ | -------------- | -------------------- | --------------------- |
| `payment_received`       | customer | Payment confirmed                          | payments@      | Dispatcher writes it | yes                   |
| `payment_failed`         | customer | Payment attempt failed                     | payments@      | DB trigger on outbox | yes                   |
| `order_placed`           | customer | Cash order placed, not yet accepted        | orders@        | DB trigger on table  | no                    |
| `order_confirmed`        | customer | Order confirmed                            | orders@        | DB trigger on outbox | yes                   |
| `order_status_changed`   | customer | Vendor moves the order status              | orders@        | DB trigger on outbox | no                    |
| `order_shipped`          | customer | Order shipped                              | orders@        | DB trigger on outbox | yes                   |
| `order_ready_pickup`     | customer | Order ready for pickup (PIN on order page) | orders@        | DB trigger on outbox | yes                   |
| `order_delivered`        | customer | Order delivered                            | orders@        | DB trigger on outbox | yes                   |
| `order_delivered_report` | customer | Goods delivered, report deadline (off)     | orders@        | From row above       | no                    |
| `order_completed`        | customer | Order completed                            | orders@        | DB trigger on outbox | yes                   |
| `order_cancelled`        | customer | Order cancelled                            | orders@        | DB trigger on outbox | yes                   |
| `order_refund_required`  | customer | Vendor cancels a paid order                | orders@        | Dispatcher writes it | no                    |
| `dispute_resolved`       | customer | Dispute resolved                           | orders@        | DB trigger on outbox | yes                   |
| `business_verified`      | customer | Business buyer verified                    | vendors@       | Dispatcher writes it | no                    |
| `business_rejected`      | customer | Business buyer rejected                    | vendors@       | Dispatcher writes it | no                    |
| `rfq_quoted`             | customer | Provider sends a quote                     | orders@        | DB trigger on outbox | yes                   |
| `rfq_expired`            | customer | Request expired with no quote              | orders@        | Dispatcher writes it | no                    |
| `enquiry_reply`          | customer | Seller replies to a question               | orders@        | Dispatcher writes it | no                    |
| `event_cancelled`        | customer | Event cancelled                            | orders@        | Dispatcher writes it | yes                   |
| `event_schedule_changed` | customer | Event date/venue changed                   | orders@        | Dispatcher writes it | yes                   |
| `ticket_issued`          | customer | Tickets issued                             | orders@        | DB trigger on table  | yes                   |
| `flag_dismissed`         | customer | Admin dismisses the user's report          | orders@        | Dispatcher writes it | no                    |

`order_delivered_report` is email only, once per goods order, and is off unless
`ORDER_DELIVERED_EMAIL_ENABLED=true`. If the `order_delivered` WhatsApp row would also turn into
an email for that order, the dispatcher closes it without sending.
A send whose outcome is unknown counts as possibly sent: nothing else is emailed by itself, the
row stays `failed` with `delivery_unknown`, and the order gets an `order.delivered_email_unknown`
entry in the admin audit log. Staff check the email provider's log before doing anything by hand.
The row is parked only once that entry is written; until then it stays pending and is not resent.
The switch is checked again just before each send: switched off, a queued email or retry is held
(`delivered_email_switched_off`) and the ordinary message goes as usual.
While the email has no outcome the ordinary message waits, for at most 2 hours
(`DELIVERED_EMAIL_MAX_WAIT`). Then it is parked `failed` with `delivered_email_still_pending`,
never sent by itself, and the order gets an `order.delivered_message_parked` audit-log entry.
The 2 hours count while the dispatcher keeps looking; after a break of 30 minutes they restart, unless the wait was within 10 minutes of its end.
Once one message of an order is parked, its other "delivered" messages are parked too.
A message waiting because the audit log cannot be read or written has the same limit. At the
limit, an error is logged with `alert=delivered_message_needs_staff`. Sentry gets one issue per
order, so one email each, for the first 5 orders of a day (UTC) in each server process; later
orders share one "more-orders" issue for that day, so it emails once. Every order still has its
own log line. A restart starts the count again. With the log unreadable,
the message is sent only if the outbox shows that the email did not go and nothing of the order
is parked; otherwise it is parked. If that send fails and is retried, the retry waits the same
limit again. With the log refusing writes, a message to be parked is
retried for 30 minutes more and then parked without its audit-log entry.
A wait that has run out stays run out: if parking fails it is retried, and the message is not sent.
If the message was still open when the email was then sent, `order.delivered_message_not_needed`
follows the "parked" entry: nothing needs doing. No such line proves nothing either way.
If the buyer's profile cannot be read, the email is not sent: it is retried for the same 2 hours,
then fails as `delivered_email_recipient_unreadable`, and the ordinary message is parked too.

## Vendor, transactional

| Template                        | Who    | When                                     | Email (stream) | In-app               | WhatsApp/SMS template |
| ------------------------------- | ------ | ---------------------------------------- | -------------- | -------------------- | --------------------- |
| `vendor_new_order`              | vendor | New order placed                         | orders@        | DB trigger on outbox | yes                   |
| `service_quote_accepted`        | vendor | Customer accepts a quote                 | orders@        | DB trigger on outbox | yes                   |
| `rfq_opened`                    | vendor | Customer opens a request                 | orders@        | DB trigger on outbox | yes                   |
| `rfq_job_broadcast`             | vendor | Job matches the vendor's category        | orders@        | DB trigger on outbox | yes                   |
| `enquiry_opened`                | vendor | Customer asks a question                 | orders@        | Dispatcher writes it | no                    |
| `product_question_asked`        | vendor | Customer asks a product question         | orders@        | Dispatcher writes it | no                    |
| `review_received`               | vendor | Customer leaves a review                 | orders@        | Dispatcher writes it | no                    |
| `return-vendor-action-required` | vendor | Customer starts a return                 | orders@        | Dispatcher writes it | no                    |
| `dispute_opened`                | vendor | Dispute opened on the vendor's order     | orders@        | DB trigger on table  | yes                   |
| `payout_sent`                   | vendor | Payout sent                              | payments@      | DB trigger on outbox | yes                   |
| `payout_failed`                 | vendor | Payout failed                            | payments@      | DB trigger on outbox | yes                   |
| `payout_held`                   | vendor | Payout held (name mismatch)              | payments@      | Dispatcher writes it | no                    |
| `payout_method_changed`         | vendor | Payout number changed                    | payments@      | Dispatcher writes it | no                    |
| `low_stock_alert`               | vendor | Tracked stock at or below threshold      | orders@        | Dispatcher writes it | no                    |
| `import_quote_ready`            | vendor | Import landed-cost quote ready           | orders@        | -                    | no                    |
| `kyc_under_review`              | vendor | KYC review started                       | vendors@       | Dispatcher writes it | no                    |
| `kyc_approved`                  | vendor | KYC approved                             | vendors@       | DB trigger on outbox | no                    |
| `kyc_rejected`                  | vendor | KYC rejected                             | vendors@       | DB trigger on outbox | no                    |
| `kyc_resubmit_requested`        | vendor | KYC documents requested                  | vendors@       | Dispatcher writes it | no                    |
| `kyc_suspended`                 | vendor | KYC suspended                            | vendors@       | Dispatcher writes it | no                    |
| `kyc_revoked`                   | vendor | KYC revoked                              | vendors@       | Dispatcher writes it | no                    |
| `listing_unpublished`           | vendor | Moderation: listing unpublished          | vendors@       | Dispatcher writes it | no                    |
| `listing_removed`               | vendor | Moderation: listing removed              | vendors@       | Dispatcher writes it | no                    |
| `product_not_accepted`          | vendor | Moderation: new product not accepted     | vendors@       | Dispatcher writes it | no                    |
| `review_removed`                | vendor | Moderation: review removed               | vendors@       | Dispatcher writes it | no                    |
| `vendor_warned`                 | vendor | Moderation: warning                      | vendors@       | Dispatcher writes it | no                    |
| `vendor_suspended`              | vendor | Moderation: suspension                   | vendors@       | Dispatcher writes it | no                    |
| `clip_approved`                 | vendor | Video clip approved                      | vendors@       | Dispatcher writes it | no                    |
| `clip_rejected`                 | vendor | Video clip rejected                      | vendors@       | Dispatcher writes it | no                    |
| `clip_taken_down`               | vendor | Video clip taken down                    | vendors@       | Dispatcher writes it | no                    |
| `intake_approved`               | vendor | Intake product approved (pilot flag off) | vendors@       | Dispatcher writes it | no                    |
| `intake_changes_requested`      | vendor | Intake changes requested (flag off)      | vendors@       | Dispatcher writes it | no                    |
| `intake_rejected`               | vendor | Intake rejected (flag off)               | vendors@       | Dispatcher writes it | no                    |

## Either side

| Template    | Who  | When                              | Email (stream) | In-app               | WhatsApp/SMS template |
| ----------- | ---- | --------------------------------- | -------------- | -------------------- | --------------------- |
| `rfq_reply` | auto | Counterparty replies on a request | orders@        | Dispatcher writes it | yes                   |

## Phone number only, cannot reach by email or bell

| Template                  | Who | When                                                | Email (stream) | In-app | WhatsApp/SMS template  |
| ------------------------- | --- | --------------------------------------------------- | -------------- | ------ | ---------------------- |
| `gift_ready_pickup`       | ops | Gift pickup PIN to the recipient's phone            | none           | -      | yes                    |
| `gift_recipient_notice`   | ops | Gift notice to the recipient's phone                | none           | -      | yes                    |
| `ticket_transfer_invite`  | ops | Ticket transfer invite to a phone                   | none           | -      | no                     |
| `otp_login`               | ops | Login code (Supabase Auth sends email codes itself) | none           | -      | yes                    |
| `compliance_confirmation` | ops | STOP/opt-out reply to WhatsApp                      | none           | -      | yes                    |
| `wa_session_text`         | ops | Reply inside a vendor's open WhatsApp chat          | none           | -      | free text, no template |

## Operational (founder/ops, not user notifications)

| Template                         | Who | When                        | Email (stream) | In-app | WhatsApp/SMS template |
| -------------------------------- | --- | --------------------------- | -------------- | ------ | --------------------- |
| `courier_dispatch_request`       | ops | Courier job message         | orders@        | -      | yes                   |
| `dispatch_stale_alert`           | ops | Courier did not accept      | orders@        | -      | yes                   |
| `vendor_order_unconfirmed_alert` | ops | Vendor slow to confirm      | none           | -      | yes                   |
| `admin_cod_confirm_call`         | ops | Cash order needs a call     | orders@        | -      | no                    |
| `admin_refund_owed`              | ops | Refund owed, paid by hand   | orders@        | -      | no                    |
| `payout_failure_alert`           | ops | Founder alert via n8n email | none           | -      | no                    |
| `admin_order_support_request`    | ops | Shopper problem report      | orders@        | -      | no                    |
| `admin-support-reply`            | ops | Admin support reply         | none           | -      | no                    |
| `beta_feedback`                  | ops | Beta feedback to the team   | none           | -      | no                    |

## Marketing (consent + quiet hours; outside the never-silent set)

| Template                  | Who      | When                        | Email (stream) | In-app               | WhatsApp/SMS template |
| ------------------------- | -------- | --------------------------- | -------------- | -------------------- | --------------------- |
| `vendor_weekly_digest`    | vendor   | Weekly digest               | vendors@       | DB trigger on outbox | yes                   |
| `points_earned`           | customer | Loyalty points              | none           | DB trigger on outbox | yes                   |
| `birthday_greeting`       | customer | Birthday offer              | none           | DB trigger on outbox | yes                   |
| `price_drop_alert`        | customer | Saved item price drop       | orders@ (off)  | -                    | no                    |
| `back_in_stock_alert`     | customer | Saved item restocked        | orders@ (off)  | -                    | no                    |
| `saved_search_alert`      | customer | Saved search match          | none           | -                    | no                    |
| `review_request`          | customer | Review nudge                | orders@        | -                    | no                    |
| `abandoned_cart_recovery` | customer | Cart nudge                  | orders@        | -                    | no                    |
| `kyc_nudge`               | vendor   | Verification nudge          | vendors@       | -                    | no                    |
| `vendor_onboarding_nudge` | vendor   | Onboarding next-step nudge  | vendors@       | -                    | no                    |
| `stale_listing_alert`     | vendor   | Stale listing refresh nudge | vendors@       | -                    | no                    |

## Known gaps (need a decision, not code)

- `gift_ready_pickup`, `gift_recipient_notice`, `ticket_transfer_invite`: the recipient has
  only a phone number, no account or email. They cannot be reached until SMS or WhatsApp is
  live. Suggested: also tell the buyer/sender in-app and by email that the recipient was
  not reached.
- `intake_*` (vendor product intake lane, flag off): payload carries only a session id, so
  the vendor owner cannot be resolved yet. Email copy and in-app type exist; add the vendor
  id to the payload before turning that lane on.
- `otp_login`: login codes are sent by Supabase Auth email, not this outbox.
- Saved search alerts have no email copy by design until consent rules for email are agreed.
- Price drop and back in stock emails (#1389) are off by default (`LISTING_ALERT_EMAILS`).
  Back in stock: the per-item subscription is the consent. Price drop: the person must also have
  ticked "Send me offers" (checked at sending time; King, 27 Dec 2026). Email switched off in
  the profile wins for both. A price drop reached before the tick is not emailed later.
  Before switching it on or off, let queued alert rows drain: a row queued in one mode is
  not sent correctly in the other. The tick uses up alerts while emails are off, so a
  restock alert that fired then does not email later.
- `order_status_changed` and the lifecycle `order_confirmed`/`order_shipped` can both fire
  for one vendor action; customers may see two bell rows (pre-existing).
  Acceptance sends one message: the dispatcher drops the `confirmed` status row when an
  `order_confirmed` row exists for the same order.
