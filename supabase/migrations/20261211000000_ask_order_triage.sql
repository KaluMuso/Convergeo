-- Ask Vergeo order/refund triage (human-approved handoffs). Default OFF until security review.
--
-- Reversible:
--   delete from public.feature_flags where flag = 'ask_order_triage';
--   drop table if exists public.ask_support_handoffs;

insert into public.feature_flags (flag, enabled, description) values
  (
    'ask_order_triage',
    false,
    'Ask Vergeo may read a signed-in customer''s own order status and queue refund/dispute drafts for human agents (never auto-refund).'
  )
on conflict (flag) do nothing;

create table public.ask_support_handoffs (
  id uuid primary key default gen_random_uuid(),
  customer_id uuid not null references auth.users (id) on delete cascade,
  order_id uuid references public.orders (id) on delete set null,
  query text not null check (char_length(query) between 1 and 500),
  customer_answer text not null check (char_length(customer_answer) <= 4000),
  agent_draft_en text not null check (char_length(agent_draft_en) <= 8000),
  status text not null default 'open' check (status in ('open', 'claimed', 'closed')),
  created_at timestamptz not null default timezone('utc', now())
);

create index ask_support_handoffs_open_idx
  on public.ask_support_handoffs (created_at desc, id desc)
  where status = 'open';

create index ask_support_handoffs_customer_idx
  on public.ask_support_handoffs (customer_id, created_at desc);

comment on table public.ask_support_handoffs is
  'Ask Vergeo refund/dispute handoffs for admin support. Agent draft is English-only pending human send. Service-role writes only.';

alter table public.ask_support_handoffs enable row level security;
alter table public.ask_support_handoffs force row level security;

create policy ask_support_handoffs_admin_select
  on public.ask_support_handoffs
  for select
  to authenticated
  using (public.has_role('admin'));

revoke all on public.ask_support_handoffs from public, anon, authenticated;
grant select on public.ask_support_handoffs to authenticated;
grant all on public.ask_support_handoffs to service_role;