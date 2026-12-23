-- One flag per person per Q&A item (issue #1526).
--
-- POST /qa/{kind}/{item_id}/flag used to add 1 to flag_count on every call, so one signed-in
-- user could reach the auto-hide threshold alone and hide any product question or answer.
-- This table records who flagged what, and public.flag_qa_item() saves the person's row and
-- adds to flag_count in ONE transaction: a repeat flag from the same person changes nothing,
-- and if the count update fails the row is rolled back too, so a flag is never saved without
-- being counted (nor counted twice). The same function removes the read-then-write race the
-- API used for the count.
--
-- Placed after 20261223220000 (#1985). Additive. Reversible:
--   drop function if exists public.flag_qa_item(text, uuid, uuid, integer);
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

-- Returns true when this call counted a new flag, false when the person had already flagged
-- the item. Raises when the item does not exist, which rolls the flag row back.
create or replace function public.flag_qa_item(
  p_kind text,
  p_item_id uuid,
  p_user_id uuid,
  p_hide_at integer
) returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  inserted integer;
  touched integer;
begin
  if p_kind not in ('questions', 'answers') then
    raise exception 'invalid kind %', p_kind;
  end if;
  insert into public.qa_flags (kind, item_id, user_id)
  values (p_kind, p_item_id, p_user_id)
  on conflict do nothing;
  get diagnostics inserted = row_count;
  if inserted = 0 then
    return false;
  end if;
  if p_kind = 'questions' then
    update public.product_questions
       set flag_count = flag_count + 1,
           status = case when flag_count + 1 >= p_hide_at then 'hidden' else status end
     where id = p_item_id and status <> 'pending';
  else
    update public.product_answers
       set flag_count = flag_count + 1,
           status = case when flag_count + 1 >= p_hide_at then 'hidden' else status end
     where id = p_item_id and status <> 'pending';
  end if;
  get diagnostics touched = row_count;
  if touched = 0 then
    raise exception 'qa item % not found', p_item_id;
  end if;
  return true;
end;
$$;

revoke all on function public.flag_qa_item(text, uuid, uuid, integer) from public;
revoke execute on function public.flag_qa_item(text, uuid, uuid, integer)
  from public, anon, authenticated;
grant execute on function public.flag_qa_item(text, uuid, uuid, integer) to service_role;
