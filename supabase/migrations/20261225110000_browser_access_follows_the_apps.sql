-- Browser roles: keep only the direct table access the apps use.
--
-- The three web apps and the vendor mobile app write catalogue, shop, event, service,
-- clip, offer and review data through the API (service_role), which applies the business
-- rules. The table privileges that would allow the same writes directly are not used by
-- any app, page, job or script, so they are removed. Reads keep working; columns written
-- for platform staff or for the API alone are taken out of the readable list.
--
-- Not touched: carts, cart_items, addresses, profiles and the other tables where a
-- signed-in user writes their own row directly or through the API's user-token client;
-- payment, payout and ledger tables; every service_role privilege. The owner row policies
-- stay as a second lock: a policy without a privilege allows nothing.
--
-- A column added later to a table in part 2 is NOT readable by browser roles until a
-- migration grants it (safe default).
--
-- Additive and idempotent: privileges, policies, one partial unique index and one trigger
-- function. The only data change closes repeated open reports by one customer on one review.
-- Reversal (do not run casually). Restore only what each table had before:
--   grant insert, update, delete on public.vendor_locations, public.listing_images,
--     public.events, public.event_instances, public.ticket_types,
--     public.ticket_type_instances, public.ticket_type_price_tiers, public.services,
--     public.jobs, public.clip_products, public.offers,
--     public.offer_items, public.vendor_storefront_collections,
--     public.vendor_storefront_collection_items to authenticated;
--   grant insert, delete, update (caption, category_id, cloudinary_public_id, poster_url,
--     renditions, duration_s) on public.video_clips to authenticated;
--   grant insert, update on public.vendors, public.job_quotes, public.reviews,
--     public.service_reviews to authenticated;
--   grant insert, delete on public.clip_comments, public.clip_likes to authenticated;
--   grant insert on public.products, public.clip_reports to authenticated;
--   (public.vendor_listings had no browser write privilege already: grant nothing);
--   grant select on the part 2 tables to the roles named there;
--   recreate platform_config_select_authenticated with using (true) (0008_config.sql) and
--   jobs_matched_provider_select (0004_services_events.sql);
--   part 5: grant insert on public.flags to authenticated, recreate flags_reporter_insert
--   with check (reporter_user_id = (select auth.uid())), drop the index (repeated reports stay
--   dismissed);
--   part 6: the function body and comment in 0054_service_reviews.sql.

-- 1. Written only through the API.
revoke insert, update, delete, truncate on table
  public.vendors, public.vendor_locations, public.vendor_listings,
  public.vendor_storefront_collections, public.vendor_storefront_collection_items,
  public.products, public.listing_images,
  public.events, public.event_instances, public.ticket_types,
  public.ticket_type_instances, public.ticket_type_price_tiers,
  public.services, public.jobs, public.job_quotes,
  public.video_clips, public.clip_products, public.clip_comments, public.clip_likes,
  public.clip_reports,
  public.offers, public.offer_items,
  public.reviews, public.service_reviews
from anon, authenticated;

-- REVOKE on a table also removes column grants of that privilege, so nothing is left behind.

-- 2. Readable columns.
revoke select on table public.vendor_listings from anon, authenticated;
grant select (
  id, vendor_id, product_id, title_override, price_ngwee, condition, stock_mode, stock_qty,
  wholesale, moq, returnable, return_window_hours, status, created_at, updated_at, sku,
  compare_at_ngwee, sale_unit, unit_step_milli, min_steps, fulfilment_mode, lead_time_days,
  defect_notes, product_class, vendor_capacity_per_week, category_id, description,
  attributes, pricing_mode, price_from_ngwee, price_to_ngwee,
  price_per_base_unit_microngwee, currency_code, condition_detail, mileage_km,
  fulfilment_options, free_delivery, weight_grams, made_in_zambia_status,
  made_in_zambia_claimed_at, made_in_zambia_reviewed_at, barcode
) on table public.vendor_listings to anon, authenticated;

revoke select on table public.offers from anon, authenticated;
grant select (
  id, vendor_id, offer_type, status, title, starts_at, ends_at, buy_qty, get_qty,
  bundle_pricing, addon_percent_off, bundle_price_ngwee, buy_n, pay_m, gift_stock_total,
  gift_stock_reserved, max_applications_per_order, per_customer_limit, paused_by_admin,
  created_at, updated_at
) on table public.offers to anon, authenticated;

revoke select on table public.events from anon, authenticated;
grant select (
  id, organiser_vendor_id, title, slug, description, venue, lat, lng, images, status,
  created_at, updated_at, category_slug, landmark, event_type, visibility,
  refund_policy_key, age_restriction, terms, recurrence_rule, recurrence_timezone,
  recurrence_until, recurrence_horizon_days, platform_fee_payer, cancellation_reason,
  cancelled_at, city, id_check_enabled, archetype, archetype_details
) on table public.events to anon, authenticated;

revoke select on table public.fx_rates from anon, authenticated;
grant select (
  id, base_currency, quote_currency, rate_zmw_per_usd_micros, source, effective_at,
  expires_at, created_at, superseded_at
) on table public.fx_rates to anon, authenticated;

revoke select on table public.tickets from anon, authenticated;
grant select (
  id, instance_id, ticket_type_id, holder_user_id, order_item_id, status, checked_in_at,
  created_at, updated_at, holder_name
) on table public.tickets to authenticated;

revoke select on table public.vendor_plan_assignments from anon, authenticated;
grant select (
  id, vendor_id, plan_key, source, billing_status, paid_through, assigned_at, created_at,
  updated_at, branch_billing_role, addon_price_ngwee
) on table public.vendor_plan_assignments to authenticated;

revoke select on table public.vendor_plan_overrides from anon, authenticated;
grant select (
  id, vendor_id, max_listings, unlimited_listings, max_images_per_listing, expires_at,
  created_at, updated_at
) on table public.vendor_plan_overrides to authenticated;

revoke select on table public.listing_evidence from anon, authenticated;
grant select (
  id, listing_id, evidence_type, storage_key, visibility, verification_status, created_at,
  reviewed_at
) on table public.listing_evidence to authenticated;

revoke select on table public.ask_user_tiers from anon, authenticated;
grant select (
  user_id, tier, expires_at, created_at, updated_at
) on table public.ask_user_tiers to authenticated;

revoke select on table public.points_ledger from anon, authenticated;
grant select (
  id, user_id, points, reason, order_id, review_id, reverses_entry_id, created_at
) on table public.points_ledger to authenticated;

-- 3. Settings: the apps read one key as the signed-in user; the API reads the rest.
drop policy if exists platform_config_select_authenticated on public.platform_config;
create policy platform_config_select_authenticated
  on public.platform_config
  for select
  to authenticated
  using (key = 'waha_intake_vendor_allowlist' or public.has_role('admin'));

comment on policy platform_config_select_authenticated on public.platform_config is
  'Signed-in users read only the vendor intake allowlist key; admins read every setting.';

-- 4. Service requests reach a provider through the API, which matches them first.
drop policy if exists jobs_matched_provider_select on public.jobs;

-- 5. A review report from the shop page: the customer sends which review and why. The
-- database sets the rest, and one customer has one open report per review. Reports of
-- other kinds are written by the API.
revoke insert on table public.flags from anon, authenticated;
grant insert (entity_type, entity_id, reason, reporter_user_id)
  on table public.flags to authenticated;

drop policy if exists flags_reporter_insert on public.flags;
create policy flags_reporter_insert on public.flags
  for insert to authenticated
  with check (
    reporter_user_id = (select auth.uid())
    and entity_type = 'review'
    and char_length(reason) <= 500
    and reason ~ '\S'
    and exists (
      select 1 from public.reviews r where r.id = flags.entity_id and r.status = 'published'
    )
  );

-- Earlier repeats would stop the index from being created: keep the first, close the rest.
-- No staff member acted, so there is no audit row.
update public.flags f
set status = 'dismissed'
where f.entity_type = 'review'
  and f.status = 'open'
  and exists (
    select 1
    from public.flags k
    where k.entity_type = 'review'
      and k.status = 'open'
      and k.reporter_user_id = f.reporter_user_id
      and k.entity_id = f.entity_id
      and (k.created_at, k.id) < (f.created_at, f.id)
  );

create unique index if not exists flags_one_open_review_report_per_user
  on public.flags (reporter_user_id, entity_id)
  where entity_type = 'review' and status = 'open';

-- 6. Service reviews are written by the API, which has already matched the customer. The
-- engagement check therefore accepts service_role; every other rule in it is unchanged.
create or replace function public.validate_service_review_verified_engagement()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  job_customer_id uuid;
  jwt_role text := coalesce(auth.jwt() ->> 'role', '');
begin
  if session_user in ('postgres', 'supabase_admin') then
    return new;
  end if;

  select customer_id into job_customer_id
  from public.jobs
  where id = new.job_id;

  if job_customer_id is null then
    raise exception 'job not found for service review';
  end if;

  if jwt_role <> 'service_role' and job_customer_id is distinct from auth.uid() then
    raise exception 'service review author must be the job customer';
  end if;

  if new.customer_id is distinct from job_customer_id then
    raise exception 'service review customer_id must match the job customer';
  end if;

  -- The provider must be the one whose quote was accepted for this job.
  if not exists (
    select 1
    from public.job_quotes q
    where q.job_id = new.job_id
      and q.status = 'accepted'
      and q.provider_vendor_id = new.provider_vendor_id
  ) then
    raise exception 'service review provider must match the accepted quote';
  end if;

  -- The service order for this job must be completed (job done AND vendor paid).
  if not exists (
    select 1
    from public.order_item_services ois
    join public.order_items oi on oi.id = ois.order_item_id
    join public.orders o on o.id = oi.order_id
    where ois.job_id = new.job_id
      and o.status = 'completed'
  ) then
    raise exception 'service review requires a completed service order';
  end if;

  return new;
end;
$$;

comment on function public.validate_service_review_verified_engagement() is
  'Enforces verified engagement: the customer must match the job (auth.uid(), or the API as service_role), the provider must match the accepted quote, and the service order must be completed.';
