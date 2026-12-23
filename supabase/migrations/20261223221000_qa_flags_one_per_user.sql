-- One flag per person per Q&A item (issue #1526).
--
-- POST /qa/{kind}/{item_id}/flag used to add 1 to flag_count on every call, so one signed-in
-- user could reach the auto-hide threshold alone and hide any product question or answer.
-- This table records who flagged what; the API inserts a row first and only counts a flag
-- when the row is new. Repeat flags from the same user are a no-op.
--
-- Placed after 20261223220000 (#1985). Additive. Reversible:
--   drop table if exists public.qa_flags;

create table if not exists public.qa_flags (
  kind text not null check (kind in ('questions', 'answers')),
  item_id uuid not null,
  user_id uuid not null references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (kind, item_id, user_id)
);

alter table public.qa_flags enable row level security;
alter table public.qa_flags force row level security;
revoke all on public.qa_flags from public, anon, authenticated;
grant select, insert on public.qa_flags to service_role;

comment on table public.qa_flags is
  'Who flagged which product question or answer; one row per user per item. Server-only.';
