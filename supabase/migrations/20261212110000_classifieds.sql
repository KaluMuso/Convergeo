-- Classifieds (C1): property / rental / vehicle / land+commercial listings.
-- Feature flag ``classifieds_live``, default OFF. Verified vendors only; free
-- listings; no payments. King option B (2026-12-11): no separate classified
-- seller profile or per-listing phone — contact is the vendor shop WhatsApp
-- (``vendors.whatsapp_msisdn``), snapshotted in ``classified_listing_contacts``
-- at save time; public payloads expose opaque ``seller_handle`` only (no
-- vendor_id, no phone).
--
-- Tables
--   classified_listings          core listing row + kind-specific details jsonb
--   classified_listing_contacts  seller phone (service-role read/write only)
--   classified_enquiries         buyer messages; phone reveal on vendor reply
--   classified_viewings          viewing requests
--   classified_reports           abuse reports (3 unique -> hidden_pending_review)
--
-- Writes: SECURITY DEFINER functions only (search_path pinned). RLS FORCE on all
-- tables. Public SELECT on live, unexpired listings only; parties see their rows.
--
-- Reversible while flag has never shipped (drop functions + tables + flag row).

-- ---------------------------------------------------------------------------
-- 1. Flag
-- ---------------------------------------------------------------------------

insert into public.feature_flags (flag, enabled, description) values
  ('classifieds_live', false,
   'Classifieds browse + vendor listings (property, rental, vehicle, land/commercial).')
on conflict (flag) do nothing;

-- ---------------------------------------------------------------------------
-- 2. Tables
-- ---------------------------------------------------------------------------

create table if not exists public.classified_listings (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  seller_handle text not null,
  listing_kind text not null,
  status text not null default 'draft',
  title text not null,
  description text not null default '',
  price_ngwee bigint not null,
  province text,
  district text,
  landmark text,
  lat double precision,
  lng double precision,
  details jsonb not null default '{}'::jsonb,
  duplicate_fingerprint text not null,
  search_vector tsvector generated always as (
    to_tsvector(
      'simple',
      coalesce(title, '') || ' ' || coalesce(description, '') || ' ' ||
      coalesce(province, '') || ' ' || coalesce(district, '') || ' ' ||
      coalesce(landmark, '')
    )
  ) stored,
  published_at timestamptz,
  expires_at timestamptz,
  report_count integer not null default 0,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint classified_listings_kind_check
    check (listing_kind in ('property', 'rental', 'vehicle', 'land_commercial')),
  constraint classified_listings_status_check
    check (
      status in (
        'draft',
        'live',
        'expired',
        'hidden_pending_review',
        'sold',
        'removed'
      )
    ),
  constraint classified_listings_seller_handle_format
    check (seller_handle ~ '^cls_[a-z0-9]{8,16}$'),
  constraint classified_listings_title_length
    check (char_length(btrim(title)) between 3 and 120),
  constraint classified_listings_description_length
    check (char_length(description) <= 8000),
  constraint classified_listings_price_nonneg check (price_ngwee >= 0),
  constraint classified_listings_coords_check
    check (
      (lat is null and lng is null)
      or (lat between -90 and 90 and lng between -180 and 180)
    )
);

create index if not exists classified_listings_vendor_status_idx
  on public.classified_listings (vendor_id, status, updated_at desc);
create index if not exists classified_listings_live_browse_idx
  on public.classified_listings (listing_kind, published_at desc)
  where status = 'live';
create index if not exists classified_listings_search_idx
  on public.classified_listings using gin (search_vector);
create unique index if not exists classified_listings_dup_guard_uidx
  on public.classified_listings (vendor_id, duplicate_fingerprint)
  where status in ('draft', 'live');
create unique index if not exists classified_listings_seller_handle_uidx
  on public.classified_listings (seller_handle);

comment on table public.classified_listings is
  'Classified listings. Live rows are public-read; contact phone lives in classified_listing_contacts.';

create table if not exists public.classified_listing_contacts (
  listing_id uuid primary key references public.classified_listings (id) on delete cascade,
  seller_phone_e164 text not null,
  created_at timestamptz not null default timezone('utc', now()),
  constraint classified_listing_contacts_phone_format
    check (seller_phone_e164 ~ '^\+[1-9]\d{7,14}$')
);

comment on table public.classified_listing_contacts is
  'Seller phone for a classified listing. No client SELECT grant — API only.';

create table if not exists public.classified_enquiries (
  id uuid primary key default gen_random_uuid(),
  listing_id uuid not null references public.classified_listings (id) on delete cascade,
  customer_id uuid not null references auth.users (id) on delete cascade,
  message text not null,
  status text not null default 'open',
  seller_reply text,
  seller_replied_at timestamptz,
  phone_revealed_at timestamptz,
  constraint classified_enquiries_seller_reply_length
    check (seller_reply is null or char_length(seller_reply) <= 2000),
  created_at timestamptz not null default timezone('utc', now()),
  constraint classified_enquiries_message_length
    check (char_length(btrim(message)) between 1 and 2000),
  constraint classified_enquiries_status_check
    check (status in ('open', 'replied', 'closed'))
);

create index if not exists classified_enquiries_listing_idx
  on public.classified_enquiries (listing_id, created_at desc);
create index if not exists classified_enquiries_customer_idx
  on public.classified_enquiries (customer_id, created_at desc);

create table if not exists public.classified_viewings (
  id uuid primary key default gen_random_uuid(),
  listing_id uuid not null references public.classified_listings (id) on delete cascade,
  customer_id uuid not null references auth.users (id) on delete cascade,
  preferred_at timestamptz not null,
  note text,
  status text not null default 'requested',
  created_at timestamptz not null default timezone('utc', now()),
  constraint classified_viewings_note_length
    check (note is null or char_length(note) <= 500),
  constraint classified_viewings_status_check
    check (status in ('requested', 'confirmed', 'declined', 'cancelled'))
);

create index if not exists classified_viewings_listing_idx
  on public.classified_viewings (listing_id, created_at desc);
create index if not exists classified_viewings_customer_idx
  on public.classified_viewings (customer_id, created_at desc);

create table if not exists public.classified_reports (
  id uuid primary key default gen_random_uuid(),
  listing_id uuid not null references public.classified_listings (id) on delete cascade,
  reporter_id uuid not null references auth.users (id) on delete cascade,
  reason text not null,
  weight smallint not null default 1,
  created_at timestamptz not null default timezone('utc', now()),
  constraint classified_reports_weight_positive check (weight > 0),
  constraint classified_reports_reason_length
    check (char_length(btrim(reason)) between 3 and 500),
  constraint classified_reports_unique_reporter unique (listing_id, reporter_id)
);

create index if not exists classified_reports_listing_idx
  on public.classified_reports (listing_id, created_at desc);

-- ---------------------------------------------------------------------------
-- 3. Helpers
-- ---------------------------------------------------------------------------

create or replace function private.classifieds_enabled()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(
    (select enabled from public.feature_flags where flag = 'classifieds_live'),
    false
  );
$$;

create or replace function private.classified_vendor_owner(p_vendor_id uuid, p_actor uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.vendors v
    where v.id = p_vendor_id and v.owner_user_id = p_actor
  );
$$;

create or replace function private.classified_vendor_verified(p_vendor_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.vendors v
    where v.id = p_vendor_id and v.status = 'active'
  )
  and coalesce(
    (
      select k.status
      from public.kyc_records k
      where k.vendor_id = p_vendor_id
      order by k.created_at desc
      limit 1
    ),
    ''
  ) = 'approved';
$$;

create or replace function private.classified_reporter_weight(p_reporter_id uuid)
returns smallint
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_created timestamptz;
begin
  select p.created_at into v_created from public.profiles p where p.id = p_reporter_id;
  if not found or v_created > timezone('utc', now()) - interval '24 hours' then
    return 0;
  end if;
  return 1;
end;
$$;

revoke all on function private.classifieds_enabled() from public, anon, authenticated;
revoke all on function private.classified_vendor_owner(uuid, uuid) from public, anon, authenticated;
revoke all on function private.classified_vendor_verified(uuid) from public, anon, authenticated;
revoke all on function private.classified_reporter_weight(uuid) from public, anon, authenticated;
revoke all on function private.classified_fingerprint(text, text, bigint) from public, anon, authenticated;
revoke all on function private.classified_vehicle_logbook_ok(jsonb) from public, anon, authenticated;

create or replace function private.classified_fingerprint(
  p_title text,
  p_kind text,
  p_price bigint
)
returns text
language sql
immutable
as $$
  select md5(lower(btrim(p_title)) || '|' || p_kind || '|' || p_price::text);
$$;

create or replace function private.classified_vehicle_logbook_ok(p_details jsonb)
returns boolean
language sql
immutable
as $$
  select coalesce((p_details ->> 'logbook_held')::boolean, false) = true;
$$;

-- ---------------------------------------------------------------------------
-- 4. Status guard (no raw client status UPDATE)
-- ---------------------------------------------------------------------------

create or replace function private.guard_classified_listing_status()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if current_setting('vergeo.classified_transition', true) = '1' then
    return new;
  end if;
  if tg_op = 'UPDATE' and new.status is distinct from old.status then
    raise exception 'classified status is server-controlled' using errcode = '42501';
  end if;
  return new;
end;
$$;

drop trigger if exists classified_listings_guard_status on public.classified_listings;
create trigger classified_listings_guard_status
  before update on public.classified_listings
  for each row
  execute function private.guard_classified_listing_status();

-- ---------------------------------------------------------------------------
-- 5. Transition + audit
-- ---------------------------------------------------------------------------

create or replace function public.classified_transition_listing(
  p_listing_id uuid,
  p_to text,
  p_actor uuid
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  row public.classified_listings%rowtype;
  is_owner boolean;
  is_admin boolean;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;

  select * into row
  from public.classified_listings
  where id = p_listing_id
  for update;
  if not found then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;

  select private.classified_vendor_owner(row.vendor_id, p_actor) into is_owner;
  select public.has_role('admin') into is_admin;

  if p_to = 'live' and row.status = 'hidden_pending_review' then
    if not is_admin then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if not private.classified_vendor_verified(row.vendor_id) then
      raise exception 'classifieds:vendor_not_verified' using errcode = 'P0001';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'live',
           expires_at = greatest(
             coalesce(row.expires_at, timezone('utc', now())),
             timezone('utc', now()) + interval '7 days'
           ),
           updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  elsif p_to = 'live' then
    if not is_owner then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if not private.classified_vendor_verified(row.vendor_id) then
      raise exception 'classifieds:vendor_not_verified' using errcode = 'P0001';
    end if;
    if row.status not in ('draft', 'expired') then
      raise exception 'classifieds:invalid_transition' using errcode = '55000';
    end if;
    if row.listing_kind = 'vehicle'
      and not private.classified_vehicle_logbook_ok(row.details) then
      raise exception 'classifieds:logbook_required' using errcode = 'P0001';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'live',
           published_at = timezone('utc', now()),
           expires_at = timezone('utc', now()) + interval '30 days',
           updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  elsif p_to = 'expired' then
    if not (is_admin or auth.role() = 'service_role') then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if row.status <> 'live' then
      raise exception 'classifieds:invalid_transition' using errcode = '55000';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'expired', updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  elsif p_to = 'sold' then
    if not is_owner then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if row.status <> 'live' then
      raise exception 'classifieds:invalid_transition' using errcode = '55000';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'sold', updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  elsif p_to = 'removed' then
    if not is_owner then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if row.status not in ('draft', 'live', 'expired', 'hidden_pending_review') then
      raise exception 'classifieds:invalid_transition' using errcode = '55000';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'removed', updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  elsif p_to = 'hidden_pending_review' then
    if not (
      is_admin
      or auth.role() = 'service_role'
      or current_setting('vergeo.classified_auto_hide', true) = '1'
    ) then
      raise exception 'classifieds:forbidden' using errcode = '42501';
    end if;
    if row.status <> 'live' then
      raise exception 'classifieds:invalid_transition' using errcode = '55000';
    end if;
    perform set_config('vergeo.classified_transition', '1', true);
    update public.classified_listings
       set status = 'hidden_pending_review', updated_at = timezone('utc', now())
     where id = p_listing_id;
    perform set_config('vergeo.classified_transition', '', true);
  else
    raise exception 'classifieds:unknown_status' using errcode = '22023';
  end if;

  insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
  values (
    p_actor,
    'classified_listing.' || p_to,
    'classified_listing',
    p_listing_id,
    jsonb_build_object('status', row.status),
    jsonb_build_object('status', p_to)
  );
  return p_to;
end;
$$;

create or replace function public.classified_upsert_listing(
  p_listing_id uuid,
  p_vendor_id uuid,
  p_actor uuid,
  p_kind text,
  p_title text,
  p_description text,
  p_price_ngwee bigint,
  p_province text,
  p_district text,
  p_landmark text,
  p_lat double precision,
  p_lng double precision,
  p_details jsonb
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_id uuid;
  v_fp text;
  v_handle text;
  v_whatsapp text;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  if not private.classified_vendor_owner(p_vendor_id, p_actor) then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  if not private.classified_vendor_verified(p_vendor_id) then
    raise exception 'classifieds:vendor_not_verified' using errcode = 'P0001';
  end if;

  select v.whatsapp_msisdn into v_whatsapp
  from public.vendors v
  where v.id = p_vendor_id;
  if v_whatsapp is null or v_whatsapp !~ '^\+[1-9]\d{7,14}$' then
    raise exception 'classifieds:whatsapp_required' using errcode = 'P0001';
  end if;

  v_fp := private.classified_fingerprint(p_title, p_kind, p_price_ngwee);

  if p_listing_id is null then
    v_handle := 'cls_' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 12);
    insert into public.classified_listings (
      vendor_id, seller_handle, listing_kind, title, description, price_ngwee,
      province, district, landmark, lat, lng, details, duplicate_fingerprint
    ) values (
      p_vendor_id, v_handle, p_kind, btrim(p_title), coalesce(p_description, ''), p_price_ngwee,
      p_province, p_district, p_landmark, p_lat, p_lng,
      coalesce(p_details, '{}'::jsonb), v_fp
    )
    returning id into v_id;
  else
    select id into v_id from public.classified_listings
    where id = p_listing_id and vendor_id = p_vendor_id for update;
    if not found then
      raise exception 'classifieds:not_found' using errcode = 'P0002';
    end if;
    update public.classified_listings
       set listing_kind = p_kind,
           title = btrim(p_title),
           description = coalesce(p_description, ''),
           price_ngwee = p_price_ngwee,
           province = p_province,
           district = p_district,
           landmark = p_landmark,
           lat = p_lat,
           lng = p_lng,
           details = coalesce(p_details, '{}'::jsonb),
           duplicate_fingerprint = v_fp,
           updated_at = timezone('utc', now())
     where id = p_listing_id;
    v_id := p_listing_id;
  end if;

  insert into public.classified_listing_contacts (listing_id, seller_phone_e164)
  values (v_id, v_whatsapp)
  on conflict (listing_id) do update
    set seller_phone_e164 = excluded.seller_phone_e164;

  return v_id;
exception
  when unique_violation then
    raise exception 'classifieds:duplicate' using errcode = '23505';
end;
$$;

create or replace function public.classified_renew_listing(
  p_listing_id uuid,
  p_actor uuid
)
returns timestamptz
language plpgsql
security definer
set search_path = ''
as $$
declare
  row public.classified_listings%rowtype;
  v_expires timestamptz;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into row from public.classified_listings where id = p_listing_id for update;
  if not found then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  if not private.classified_vendor_owner(row.vendor_id, p_actor) then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  if not private.classified_vendor_verified(row.vendor_id) then
    raise exception 'classifieds:vendor_not_verified' using errcode = 'P0001';
  end if;
  if row.status = 'expired' then
    perform public.classified_transition_listing(p_listing_id, 'live', p_actor);
    select expires_at into v_expires from public.classified_listings where id = p_listing_id;
    return v_expires;
  end if;
  if row.status <> 'live' then
    raise exception 'classifieds:invalid_transition' using errcode = '55000';
  end if;
  v_expires := timezone('utc', now()) + interval '30 days';
  update public.classified_listings
     set expires_at = v_expires, updated_at = timezone('utc', now())
   where id = p_listing_id;
  return v_expires;
end;
$$;

create or replace function public.classified_create_enquiry(
  p_listing_id uuid,
  p_customer_id uuid,
  p_message text
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_listing public.classified_listings%rowtype;
  v_id uuid;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into v_listing from public.classified_listings where id = p_listing_id;
  if not found or v_listing.status <> 'live' or v_listing.expires_at <= timezone('utc', now()) then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  insert into public.classified_enquiries (listing_id, customer_id, message)
  values (p_listing_id, p_customer_id, btrim(p_message))
  returning id into v_id;
  return v_id;
end;
$$;

create or replace function public.classified_reply_enquiry(
  p_enquiry_id uuid,
  p_actor uuid,
  p_reply text
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  e public.classified_enquiries%rowtype;
  l public.classified_listings%rowtype;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into e from public.classified_enquiries where id = p_enquiry_id for update;
  if not found then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  select * into l from public.classified_listings where id = e.listing_id;
  if not private.classified_vendor_owner(l.vendor_id, p_actor) then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  update public.classified_enquiries
     set status = 'replied',
         seller_reply = btrim(p_reply),
         seller_replied_at = timezone('utc', now()),
         phone_revealed_at = timezone('utc', now())
   where id = p_enquiry_id;
end;
$$;

create or replace function public.classified_reveal_seller_phone(
  p_enquiry_id uuid,
  p_customer_id uuid
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  e public.classified_enquiries%rowtype;
  phone text;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into e from public.classified_enquiries where id = p_enquiry_id;
  if not found or e.customer_id <> p_customer_id then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  if e.phone_revealed_at is null then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  select c.seller_phone_e164 into phone
  from public.classified_listing_contacts c
  where c.listing_id = e.listing_id;
  if phone is null then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  return phone;
end;
$$;

create or replace function public.classified_respond_viewing(
  p_viewing_id uuid,
  p_actor uuid,
  p_decision text
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v public.classified_viewings%rowtype;
  l public.classified_listings%rowtype;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into v from public.classified_viewings where id = p_viewing_id for update;
  if not found then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  select * into l from public.classified_listings where id = v.listing_id;
  if not private.classified_vendor_owner(l.vendor_id, p_actor) then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  if v.status <> 'requested' then
    raise exception 'classifieds:invalid_transition' using errcode = '55000';
  end if;
  if p_decision = 'confirmed' then
    update public.classified_viewings set status = 'confirmed' where id = p_viewing_id;
    return 'confirmed';
  elsif p_decision = 'declined' then
    update public.classified_viewings set status = 'declined' where id = p_viewing_id;
    return 'declined';
  else
    raise exception 'classifieds:unknown_status' using errcode = '22023';
  end if;
end;
$$;

create or replace function public.classified_create_viewing(
  p_listing_id uuid,
  p_customer_id uuid,
  p_preferred_at timestamptz,
  p_note text
)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_listing public.classified_listings%rowtype;
  v_id uuid;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into v_listing from public.classified_listings where id = p_listing_id;
  if not found or v_listing.status <> 'live' or v_listing.expires_at <= timezone('utc', now()) then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  insert into public.classified_viewings (listing_id, customer_id, preferred_at, note)
  values (p_listing_id, p_customer_id, p_preferred_at, p_note)
  returning id into v_id;
  return v_id;
end;
$$;

create or replace function public.classified_report_listing(
  p_listing_id uuid,
  p_reporter_id uuid,
  p_reason text
)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_listing public.classified_listings%rowtype;
  v_weight smallint;
  v_score integer;
begin
  if not private.classifieds_enabled() then
    raise exception 'classifieds:disabled' using errcode = 'P0001';
  end if;
  select * into v_listing from public.classified_listings where id = p_listing_id for update;
  if not found then
    raise exception 'classifieds:not_found' using errcode = 'P0002';
  end if;
  if v_listing.status <> 'live'
    or v_listing.expires_at <= timezone('utc', now()) then
    return;
  end if;
  if exists (
    select 1 from public.vendors v
    where v.id = v_listing.vendor_id and v.owner_user_id = p_reporter_id
  ) then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  v_weight := private.classified_reporter_weight(p_reporter_id);
  if v_weight <= 0 then
    raise exception 'classifieds:forbidden' using errcode = '42501';
  end if;
  insert into public.classified_reports (listing_id, reporter_id, reason, weight)
  values (p_listing_id, p_reporter_id, btrim(p_reason), v_weight)
  on conflict (listing_id, reporter_id) do nothing;

  select coalesce(sum(weight), 0)::integer into v_score
  from public.classified_reports where listing_id = p_listing_id;

  update public.classified_listings
     set report_count = v_score, updated_at = timezone('utc', now())
   where id = p_listing_id;

  if v_score >= 3 then
    perform set_config('vergeo.classified_auto_hide', '1', true);
    perform public.classified_transition_listing(
      p_listing_id,
      'hidden_pending_review',
      p_reporter_id
    );
    perform set_config('vergeo.classified_auto_hide', '', true);
  end if;
end;
$$;

create or replace function public.classified_expire_listings()
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_row public.classified_listings%rowtype;
  v_n integer := 0;
begin
  if not private.classifieds_enabled() then
    return 0;
  end if;
  for v_row in
    select * from public.classified_listings
    where status = 'live' and expires_at <= timezone('utc', now())
    for update skip locked
  loop
    perform public.classified_transition_listing(
      v_row.id,
      'expired',
      (select owner_user_id from public.vendors where id = v_row.vendor_id)
    );
    v_n := v_n + 1;
  end loop;
  return v_n;
end;
$$;

-- ---------------------------------------------------------------------------
-- 6. RLS
-- ---------------------------------------------------------------------------

alter table public.classified_listings enable row level security;
alter table public.classified_listings force row level security;
alter table public.classified_listing_contacts enable row level security;
alter table public.classified_listing_contacts force row level security;
alter table public.classified_enquiries enable row level security;
alter table public.classified_enquiries force row level security;
alter table public.classified_viewings enable row level security;
alter table public.classified_viewings force row level security;
alter table public.classified_reports enable row level security;
alter table public.classified_reports force row level security;

create policy classified_listings_public_select
  on public.classified_listings for select to anon, authenticated
  using (
    private.classifieds_enabled()
    and status = 'live'
    and expires_at > timezone('utc', now())
  );

create policy classified_listings_vendor_select
  on public.classified_listings for select to authenticated
  using (
    exists (
      select 1 from public.vendors v
      where v.id = classified_listings.vendor_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy classified_listings_admin_select
  on public.classified_listings for select to authenticated
  using (public.has_role('admin'));

create policy classified_enquiries_customer_select
  on public.classified_enquiries for select to authenticated
  using (customer_id = (select auth.uid()));

create policy classified_enquiries_vendor_select
  on public.classified_enquiries for select to authenticated
  using (
    exists (
      select 1
      from public.classified_listings l
      join public.vendors v on v.id = l.vendor_id
      where l.id = classified_enquiries.listing_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy classified_enquiries_admin_select
  on public.classified_enquiries for select to authenticated
  using (public.has_role('admin'));

create policy classified_viewings_customer_select
  on public.classified_viewings for select to authenticated
  using (customer_id = (select auth.uid()));

create policy classified_viewings_vendor_select
  on public.classified_viewings for select to authenticated
  using (
    exists (
      select 1
      from public.classified_listings l
      join public.vendors v on v.id = l.vendor_id
      where l.id = classified_viewings.listing_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy classified_viewings_admin_select
  on public.classified_viewings for select to authenticated
  using (public.has_role('admin'));

create policy classified_reports_reporter_select
  on public.classified_reports for select to authenticated
  using (reporter_id = (select auth.uid()));

create policy classified_reports_admin_select
  on public.classified_reports for select to authenticated
  using (public.has_role('admin'));

revoke all on public.classified_listings from anon, authenticated;
grant select on public.classified_listings to anon, authenticated;
grant select, insert, update, delete on public.classified_listings to service_role;

revoke all on public.classified_listing_contacts from anon, authenticated;
grant select, insert, update, delete on public.classified_listing_contacts to service_role;

revoke all on public.classified_enquiries from anon, authenticated;
grant select on public.classified_enquiries to authenticated;
grant select, insert, update, delete on public.classified_enquiries to service_role;

revoke all on public.classified_viewings from anon, authenticated;
grant select on public.classified_viewings to authenticated;
grant select, insert, update, delete on public.classified_viewings to service_role;

revoke all on public.classified_reports from anon, authenticated;
grant select on public.classified_reports to authenticated;
grant select, insert, update, delete on public.classified_reports to service_role;

revoke all on function public.classified_transition_listing(uuid, text, uuid)
  from public, anon, authenticated;
revoke all on function public.classified_upsert_listing(
  uuid, uuid, uuid, text, text, text, bigint, text, text, text,
  double precision, double precision, jsonb
) from public, anon, authenticated;
revoke all on function public.classified_renew_listing(uuid, uuid)
  from public, anon, authenticated;
revoke all on function public.classified_create_enquiry(uuid, uuid, text)
  from public, anon, authenticated;
revoke all on function public.classified_reply_enquiry(uuid, uuid, text)
  from public, anon, authenticated;
revoke all on function public.classified_reveal_seller_phone(uuid, uuid)
  from public, anon, authenticated;
revoke all on function public.classified_respond_viewing(uuid, uuid, text)
  from public, anon, authenticated;
revoke all on function public.classified_create_viewing(uuid, uuid, timestamptz, text)
  from public, anon, authenticated;
revoke all on function public.classified_report_listing(uuid, uuid, text)
  from public, anon, authenticated;
revoke all on function public.classified_expire_listings()
  from public, anon, authenticated;

grant execute on function public.classified_transition_listing(uuid, text, uuid)
  to service_role;
grant execute on function public.classified_upsert_listing(
  uuid, uuid, uuid, text, text, text, bigint, text, text, text,
  double precision, double precision, jsonb
) to service_role;
grant execute on function public.classified_renew_listing(uuid, uuid) to service_role;
grant execute on function public.classified_create_enquiry(uuid, uuid, text) to service_role;
grant execute on function public.classified_reply_enquiry(uuid, uuid, text) to service_role;
grant execute on function public.classified_reveal_seller_phone(uuid, uuid) to service_role;
grant execute on function public.classified_respond_viewing(uuid, uuid, text) to service_role;
grant execute on function public.classified_create_viewing(uuid, uuid, timestamptz, text)
  to service_role;
grant execute on function public.classified_report_listing(uuid, uuid, text) to service_role;
grant execute on function public.classified_expire_listings() to service_role;

insert into private.rate_counter_scope_manifest (scope, description) values
  ('classifieds_browse_ip', 'Classifieds public browse/search per IP'),
  ('classifieds_write_user', 'Classifieds vendor write per user'),
  ('classifieds_enquiry_user', 'Classifieds enquiry per customer'),
  ('classifieds_report_user', 'Classifieds report per user')
on conflict (scope) do nothing;