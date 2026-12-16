-- Public product Q&A: new questions start "pending" and go live only after a
-- vendor or admin approves or answers them (issue #1552).
--
-- Additive: widens the status check and flips the column default. Existing rows
-- keep their status. Down (manual): move any 'pending' rows to 'hidden', then
--   alter table public.product_questions drop constraint product_questions_status_check;
--   alter table public.product_questions add constraint product_questions_status_check
--     check (status in ('published', 'hidden'));
--   alter table public.product_questions alter column status set default 'published';

alter table public.product_questions
  drop constraint if exists product_questions_status_check;

alter table public.product_questions
  add constraint product_questions_status_check
  check (status in ('pending', 'published', 'hidden'));

alter table public.product_questions
  alter column status set default 'pending';

create index if not exists product_questions_pending_idx
  on public.product_questions (product_id, created_at desc) where status = 'pending';

-- Pilot switch (King, 14 Dec 2026): OFF hides the Q&A box and refuses new questions.
-- Inserted OFF: King turns it on himself once this migration is live. Reversible: delete from public.feature_flags where flag = 'product_questions';
insert into public.feature_flags (flag, enabled, description) values
  ('product_questions', false,
   'Public product questions on product pages (new questions wait for the shop or an admin to approve). OFF = the question box is hidden and no new questions are accepted.')
on conflict (flag) do nothing;

-- Atomic review (King, 14 Dec 2026): a question leaves 'pending' only if its audit row is
-- written in the same transaction. Guarded update + audit insert in one function call:
-- if the audit insert fails, the status update rolls back and the question stays pending.
-- Returns true when this call moved the question, false when it was no longer pending.
-- Down: drop function if exists public.review_pending_product_question(uuid, text, uuid, text[], text);
create or replace function public.review_pending_product_question(
  p_question_id uuid,
  p_to_status text,
  p_actor uuid,
  p_actor_roles text[],
  p_action text
) returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  moved integer;
begin
  if p_to_status not in ('published', 'hidden') then
    raise exception 'invalid target status %', p_to_status;
  end if;
  update public.product_questions
     set status = p_to_status
   where id = p_question_id
     and status = 'pending';
  get diagnostics moved = row_count;
  if moved = 0 then
    return false;
  end if;
  insert into public.audit_log (actor, actor_roles, action, entity_type, entity_id, before, after)
  values (
    p_actor, p_actor_roles, p_action, 'product_questions', p_question_id,
    jsonb_build_object('status', 'pending'),
    jsonb_build_object('status', p_to_status)
  );
  return true;
end;
$$;

revoke all on function public.review_pending_product_question(uuid, text, uuid, text[], text)
  from public;
revoke execute on function public.review_pending_product_question(uuid, text, uuid, text[], text)
  from public, anon, authenticated;
grant execute on function public.review_pending_product_question(uuid, text, uuid, text[], text)
  to service_role;
