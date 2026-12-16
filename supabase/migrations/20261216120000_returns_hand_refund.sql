-- Hand-refund path for returns on cash (pay at the door) orders (#1600).
-- A cash buyer has no Mobile Money number that paid, so the automatic refund
-- payout cannot run. Accepting such a return now parks it in
-- 'awaiting_hand_refund' (no payout, no Lenco call). An admin later records the
-- refund the business sent by hand: amount, reference, who and when.
--
-- Additive only. Reverse: update returns set status = 'approved' where
-- status = 'awaiting_hand_refund'; then drop the six hand_refund_* columns,
-- drop returns_one_live_per_item_uidx, drop returns_hand_refund_recorded_chk and restore returns_status_check to
-- the original four statuses.

alter table public.returns drop constraint if exists returns_status_check;
alter table public.returns
  add constraint returns_status_check
  check (status in ('requested', 'approved', 'rejected', 'completed', 'awaiting_hand_refund'));

alter table public.returns
  add column if not exists hand_refund_ngwee bigint,
  add column if not exists hand_refund_reference text,
  add column if not exists hand_refund_recorded_by uuid references auth.users (id),
  add column if not exists hand_refund_recorded_at timestamptz,
  add column if not exists hand_refund_date date,
  add column if not exists hand_refund_msisdn text;

alter table public.returns
  add constraint returns_hand_refund_recorded_chk
  check (
    (hand_refund_ngwee is null
      and hand_refund_reference is null
      and hand_refund_recorded_by is null
      and hand_refund_recorded_at is null
      and hand_refund_date is null
      and hand_refund_msisdn is null)
    or (hand_refund_ngwee > 0
      and char_length(btrim(hand_refund_reference)) between 1 and 120
      and hand_refund_recorded_by is not null
      and hand_refund_recorded_at is not null
      and hand_refund_date is not null
      and hand_refund_msisdn ~ '^\+260[0-9]{9}$')
  );

-- One live return per order item: the app checks first, but two simultaneous requests
-- (double tap, or lane 1 plus lane 2) would otherwise both insert and both be refunded.
-- Rejected returns do not count, so a buyer can ask again after a rejection.
create unique index if not exists returns_one_live_per_item_uidx
  on public.returns (order_item_id)
  where status in ('requested', 'approved', 'awaiting_hand_refund', 'completed');
