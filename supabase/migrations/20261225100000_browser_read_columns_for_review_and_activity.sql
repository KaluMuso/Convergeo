-- Browser roles: explicit read columns, and server-only writes for reviewed records (#1634, #1636, #1637, #1639).
--
-- RLS decides WHICH rows a signed-in user may read. It cannot decide which COLUMNS.
-- These tables mix participant-facing status with fields written for platform staff,
-- so each gets an explicit column allowlist, in the style of
-- 20261212030000_lock_vendor_private_columns_from_browser_roles.sql.
--
--   kyc_records      status and submission fields only.
--   business_buyers  the applicant's own details, status and dates. Read only: all writes
--                    go through the API.
--   vendor_licences  the vendor's own details, status and dates. Read only, as above.
--   order_events     status transitions and their time.
--   clip_likes       a signed-in user sees their own likes. Totals stay public through
--                    video_clips.like_count, which is not changed here.
--
-- A column added to one of these tables later is NOT readable by browser roles until a
-- migration grants it (safe default). The apps read and write all five tables through
-- the API (service_role), whose privileges are not touched.
--
-- Additive and idempotent: privileges and policies, no data or schema change.
-- Reversal (do not run casually):
--   grant select on public.kyc_records, public.order_events to authenticated;
--   grant select, insert, update on public.business_buyers, public.vendor_licences
--     to authenticated;
--   grant select on public.clip_likes to anon;
--   and recreate clip_likes_public_select (0076_video_clips.sql),
--   business_buyers_owner_insert/_update (0038_business_buyers.sql),
--   vendor_licences_owner_insert (0084_vendor_licences.sql) and
--   vendor_licences_owner_update (20261115140100_admin_direct_writes_read_only.sql).

-- REVOKE on a table also removes that privilege's column grants, so each block below
-- starts from nothing.
revoke select on table public.kyc_records from anon, authenticated;
grant select (
  id, vendor_id, tier, doc_storage_paths, status, reviewed_at, created_at, updated_at
) on table public.kyc_records to authenticated;

-- Applications go through the API, which owns the review workflow. No app writes these two
-- tables as the signed-in user, so the owner write policies go with the privileges.
revoke select, insert, update on table public.business_buyers from anon, authenticated;
grant select (
  id, user_id, legal_name, registration_no, tpin, status, verified_at, created_at, updated_at
) on table public.business_buyers to authenticated;
drop policy if exists business_buyers_owner_insert on public.business_buyers;
drop policy if exists business_buyers_owner_update on public.business_buyers;

revoke select, insert, update on table public.vendor_licences from anon, authenticated;
grant select (
  id, vendor_id, regulated_class, regulator, licence_number, issued_on, expires_on,
  document_path, status, verified_at, created_at, updated_at, expiry_date, license_body
) on table public.vendor_licences to authenticated;
drop policy if exists vendor_licences_owner_insert on public.vendor_licences;
drop policy if exists vendor_licences_owner_update on public.vendor_licences;

revoke select on table public.order_events from anon, authenticated;
grant select (id, order_id, from_status, to_status, created_at)
  on table public.order_events to authenticated;

revoke select on table public.clip_likes from anon;
drop policy if exists clip_likes_public_select on public.clip_likes;
drop policy if exists clip_likes_self_select on public.clip_likes;
create policy clip_likes_self_select
  on public.clip_likes
  for select
  to authenticated
  using (user_id = (select auth.uid()));

comment on policy clip_likes_self_select on public.clip_likes is
  'A signed-in user reads their own likes. Public totals come from video_clips.like_count.';
