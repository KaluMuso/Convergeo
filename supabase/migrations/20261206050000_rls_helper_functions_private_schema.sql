-- Move the two RLS helper functions out of the PostgREST-exposed schema.
--
-- Supabase advisor warns that anon (and signed-in) clients can call
--   public.clip_vendor_in_pilot(uuid)
--   public.product_class_customer_released(char)
-- as RPCs. They cannot simply be revoked: seven RLS policies call them, and
-- Postgres checks EXECUTE for the *calling* role (anon/authenticated) while
-- evaluating a policy, so a bare revoke would make anonymous reads of
-- vendor_listings, vendor_listing_variants, listing_option_groups,
-- listing_option_values and video_clips fail with "permission denied".
--
-- So: (1) private.* twins with identical logic, executable by the client roles
-- (schema "private" is not exposed over the API, so they are not RPCs);
-- (2) repoint the seven policies at the private twins (roles and meaning
-- unchanged); (3) revoke EXECUTE on the public functions from PUBLIC, anon and
-- authenticated; service_role and the owner keep it. The public functions now
-- delegate to the private ones so the logic lives in one place; the
-- SECURITY DEFINER trigger enforce_product_strategy_listing_policy still calls
-- the public one as the owner.
--
-- Down (reversible):
--   alter policy vendor_listings_public_active_select on public.vendor_listings
--     using (status = 'active' and public.product_class_customer_released(product_class)
--       and exists (select 1 from public.vendors v where v.id = vendor_listings.vendor_id and v.status = 'active'));
--   alter policy vendor_listing_variants_public_select on public.vendor_listing_variants
--     using (exists (select 1 from public.vendor_listings l where l.id = vendor_listing_variants.listing_id
--       and l.status = 'active' and public.product_class_customer_released(l.product_class)));
--   alter policy listing_option_groups_public_select on public.listing_option_groups
--     using (exists (select 1 from public.vendor_listings l where l.id = listing_option_groups.listing_id
--       and l.status = 'active' and l.product_class = 'E' and public.product_class_customer_released(l.product_class)));
--   alter policy listing_option_values_public_select on public.listing_option_values
--     using (exists (select 1 from public.listing_option_groups g join public.vendor_listings l on l.id = g.listing_id
--       where g.id = listing_option_values.group_id and l.status = 'active' and l.product_class = 'E'
--       and public.product_class_customer_released(l.product_class)));
--   alter policy listing_option_groups_public_variant_select on public.listing_option_groups
--     using (kind = 'variant' and exists (select 1 from public.vendor_listings l where l.id = listing_option_groups.listing_id
--       and l.status = 'active' and public.product_class_customer_released(l.product_class)));
--   alter policy listing_option_values_public_variant_select on public.listing_option_values
--     using (exists (select 1 from public.listing_option_groups g join public.vendor_listings l on l.id = g.listing_id
--       where g.id = listing_option_values.group_id and g.kind = 'variant' and l.status = 'active'
--       and public.product_class_customer_released(l.product_class)));
--   alter policy video_clips_pilot_public_gate on public.video_clips
--     using (status <> 'published' or public.clip_vendor_in_pilot(vendor_id) or public.has_role('admin')
--       or exists (select 1 from public.vendors v where v.id = video_clips.vendor_id
--         and v.owner_user_id = (select auth.uid())));
--   grant execute on function public.clip_vendor_in_pilot(uuid) to anon, authenticated;
--   grant execute on function public.product_class_customer_released(char) to anon, authenticated;
--   -- MANDATORY, before dropping the private twins: restore the ORIGINAL public bodies.
--   -- The public functions currently delegate to private.*; dropping private first would make
--   -- public.* (and the enforce_product_strategy_listing_policy trigger) fail on every listing write.
--   create or replace function public.product_class_customer_released(p_class char(1))
--   returns boolean language sql stable security definer set search_path = '' as $fn$
--     select case p_class
--       when 'D' then exists (select 1 from public.feature_flags where flag = 'product_class_d_customer_release' and enabled)
--         and exists (select 1 from public.feature_flags where flag = 'product_class_d_operations_approved' and enabled)
--       when 'C' then exists (select 1 from public.feature_flags where flag = 'product_class_c_customer_release' and enabled)
--       when 'E' then exists (select 1 from public.feature_flags where flag = 'product_class_e_customer_release' and enabled)
--       else true
--     end; $fn$;
--   create or replace function public.clip_vendor_in_pilot(p_vendor_id uuid)
--   returns boolean language sql stable security definer set search_path = public, pg_temp as $fn$
--     select coalesce((select pc.value = 'false'::jsonb from public.platform_config pc
--                       where pc.key = 'clip_pilot_allowlist_enforced'), false)
--       or exists (select 1 from public.clip_pilot_vendors cpv where cpv.vendor_id = p_vendor_id); $fn$;
--   -- only then:
--   drop function if exists private.clip_vendor_in_pilot(uuid);
--   drop function if exists private.product_class_customer_released(char);

create schema if not exists private;

-- ---------------------------------------------------------------------------
-- 1. Private twins (same logic as the public originals)
-- ---------------------------------------------------------------------------
create or replace function private.product_class_customer_released(p_class char(1))
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select case p_class
    when 'D' then exists (select 1 from public.feature_flags where flag = 'product_class_d_customer_release' and enabled)
      and exists (select 1 from public.feature_flags where flag = 'product_class_d_operations_approved' and enabled)
    when 'C' then exists (select 1 from public.feature_flags where flag = 'product_class_c_customer_release' and enabled)
    when 'E' then exists (select 1 from public.feature_flags where flag = 'product_class_e_customer_release' and enabled)
    else true
  end;
$$;

create or replace function private.clip_vendor_in_pilot(p_vendor_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select
    coalesce(
      (select pc.value = 'false'::jsonb
         from public.platform_config pc
        where pc.key = 'clip_pilot_allowlist_enforced'),
      false
    )
    or exists (
      select 1 from public.clip_pilot_vendors cpv
       where cpv.vendor_id = p_vendor_id
    );
$$;

revoke all on function private.product_class_customer_released(char) from public;
revoke all on function private.clip_vendor_in_pilot(uuid) from public;
grant execute on function private.product_class_customer_released(char) to anon, authenticated, service_role;
grant execute on function private.clip_vendor_in_pilot(uuid) to anon, authenticated, service_role;

-- ---------------------------------------------------------------------------
-- 2. Repoint the seven policies (ALTER keeps role list and permissive/restrictive)
-- ---------------------------------------------------------------------------
alter policy vendor_listings_public_active_select on public.vendor_listings
  using (
    status = 'active'
    and private.product_class_customer_released(product_class)
    and exists (select 1 from public.vendors v where v.id = vendor_listings.vendor_id and v.status = 'active')
  );

alter policy vendor_listing_variants_public_select on public.vendor_listing_variants
  using (
    exists (
      select 1 from public.vendor_listings l
       where l.id = vendor_listing_variants.listing_id
         and l.status = 'active'
         and private.product_class_customer_released(l.product_class)
    )
  );

alter policy listing_option_groups_public_select on public.listing_option_groups
  using (
    exists (
      select 1 from public.vendor_listings l
       where l.id = listing_option_groups.listing_id
         and l.status = 'active'
         and l.product_class = 'E'
         and private.product_class_customer_released(l.product_class)
    )
  );

alter policy listing_option_values_public_select on public.listing_option_values
  using (
    exists (
      select 1 from public.listing_option_groups g
        join public.vendor_listings l on l.id = g.listing_id
       where g.id = listing_option_values.group_id
         and l.status = 'active'
         and l.product_class = 'E'
         and private.product_class_customer_released(l.product_class)
    )
  );

alter policy listing_option_groups_public_variant_select on public.listing_option_groups
  using (
    kind = 'variant'
    and exists (
      select 1 from public.vendor_listings l
       where l.id = listing_option_groups.listing_id
         and l.status = 'active'
         and private.product_class_customer_released(l.product_class)
    )
  );

alter policy listing_option_values_public_variant_select on public.listing_option_values
  using (
    exists (
      select 1 from public.listing_option_groups g
        join public.vendor_listings l on l.id = g.listing_id
       where g.id = listing_option_values.group_id
         and g.kind = 'variant'
         and l.status = 'active'
         and private.product_class_customer_released(l.product_class)
    )
  );

alter policy video_clips_pilot_public_gate on public.video_clips
  using (
    status <> 'published'
    or private.clip_vendor_in_pilot(vendor_id)
    or public.has_role('admin')
    or exists (
      select 1 from public.vendors v
       where v.id = video_clips.vendor_id
         and v.owner_user_id = (select auth.uid())
    )
  );

-- ---------------------------------------------------------------------------
-- 3. Public originals: delegate, then close the RPC surface
-- ---------------------------------------------------------------------------
create or replace function public.product_class_customer_released(p_class char(1))
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select private.product_class_customer_released(p_class);
$$;

create or replace function public.clip_vendor_in_pilot(p_vendor_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select private.clip_vendor_in_pilot(p_vendor_id);
$$;

revoke all on function public.product_class_customer_released(char) from public;
revoke all on function public.clip_vendor_in_pilot(uuid) from public;
revoke execute on function public.product_class_customer_released(char) from anon, authenticated;
revoke execute on function public.clip_vendor_in_pilot(uuid) from anon, authenticated;
grant execute on function public.product_class_customer_released(char) to service_role;
grant execute on function public.clip_vendor_in_pilot(uuid) to service_role;
