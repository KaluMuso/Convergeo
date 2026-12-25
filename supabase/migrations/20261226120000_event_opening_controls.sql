-- How events open: free tickets before paid ones, admin approval before each goes live, and
-- no sending tickets to friends yet.
--
-- 1. `event_paid_tickets_live` (OFF): buying a ticket needs this as well as `events_live`,
--    so free tickets can open first. Enforced in services/api/app/services/pilot_gate.py.
-- 2. `event_approval_required` (ON): publishing puts an event in the admin queue instead of
--    live. If the row is missing or unreadable the API still asks for approval.
-- 3. `event_ticket_sending_live` (OFF): sending a ticket to a friend. A friend claims it with
--    a confirmed phone number, so it stays closed until numbers can be confirmed.
-- 4. `event_approvals`: where each event stands in that queue. Service role only: no client
--    grants, no client policies; organisers and admins read it through the API.
--
-- Additive. Reversible:
--   drop table public.event_approvals;
--   delete from public.feature_flags
--     where flag in ('event_paid_tickets_live', 'event_approval_required',
--                    'event_ticket_sending_live');

insert into public.feature_flags (flag, enabled, description) values
  ('event_paid_tickets_live', false,
   'Paid event tickets on sale. Needs events_live too. OFF = only free tickets can be reserved.'),
  ('event_approval_required', true,
   'An admin approves every event before it goes live. OFF = organisers publish by themselves.'),
  ('event_ticket_sending_live', false,
   'Guests may send a ticket to a friend. Turn ON only once phone numbers can be confirmed.')
on conflict (flag) do nothing;

create table public.event_approvals (
  event_id uuid primary key references public.events (id) on delete cascade,
  state text not null check (state in ('pending', 'approved', 'changes_requested')),
  submitted_at timestamptz not null default now(),
  -- The event was live and a date, place or price changed, so it is waiting again.
  was_live boolean not null default false,
  decided_at timestamptz,
  decided_by uuid references auth.users (id) on delete set null,
  reason text check (char_length(reason) between 3 and 1000),
  constraint event_approvals_reason_given
    check (state <> 'changes_requested' or reason is not null)
);

create index event_approvals_pending_idx
  on public.event_approvals (submitted_at) where state = 'pending';
create index event_approvals_decided_by_idx
  on public.event_approvals (decided_by) where decided_by is not null;

alter table public.event_approvals enable row level security;
alter table public.event_approvals force row level security;
revoke all on table public.event_approvals from public, anon, authenticated;
grant select, insert, update, delete on table public.event_approvals to service_role;

comment on table public.event_approvals is
  'Admin approval of events before they go live. Written by the API only.';
