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
-- Default ON. Reversible: delete from public.feature_flags where flag = 'product_questions';
insert into public.feature_flags (flag, enabled, description) values
  ('product_questions', true,
   'Public product questions on product pages (new questions wait for the shop or an admin to approve). OFF = the question box is hidden and no new questions are accepted.')
on conflict (flag) do nothing;
