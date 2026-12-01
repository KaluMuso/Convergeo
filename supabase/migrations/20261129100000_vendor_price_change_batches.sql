-- Vendor bulk price edit: audit tables + one atomic, idempotent apply function.
--
-- Additive only: two new tables, one new function. No existing object is altered
-- (vendor_listings is only read/updated by the function at call time).
--
--   vendor_price_change_batches       one row per applied batch: actor, operation_id, kind/value.
--   vendor_price_change_batch_items   one row per changed listing: old/new price, warnings,
--                                     actor_user_id and batch_id (the price history).
--   apply_vendor_bulk_price(...)      the ONLY writer. Runs as one transaction, so a batch is
--                                     all-or-nothing, and is idempotent on (vendor_id,
--                                     operation_id): a retry returns the original result.
--
-- Access model: owners may SELECT their own rows (RLS). Every write goes through the API's
-- service role calling apply_vendor_bulk_price; clients have no INSERT/UPDATE/DELETE grant and
-- the function is executable by service_role only.
--
-- Errors raised by the function (mapped to HTTP errors by the API):
--   BP001 listing price changed since the preview (stale)  -> whole batch rolled back
--   BP002 listing missing / not owned by p_vendor_id       -> whole batch rolled back
--   BP003 operation_id reused with a different request
--   BP004 malformed items payload
--   BP005 a guard failed under the row lock (status, tier/fixed pricing, compare-at)
--
-- Down (manual, reversible; deletes audit history only, never listing prices):
--   drop function if exists public.apply_vendor_bulk_price(uuid, uuid, uuid, text, integer, text, jsonb);
--   drop table if exists public.vendor_price_change_batch_items;
--   drop table if exists public.vendor_price_change_batches;

create table if not exists public.vendor_price_change_batches (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  -- set null (not restrict) so erasing a profile is never blocked by price history.
  actor_user_id uuid references public.profiles (id) on delete set null,
  operation_id uuid not null,
  request_hash text not null check (char_length(request_hash) = 64),
  adjustment_kind text not null check (adjustment_kind in ('delta_ngwee', 'percent_bps')),
  adjustment_value integer not null,
  listing_count integer not null default 0 check (listing_count >= 0),
  applied_count integer not null default 0 check (applied_count >= 0),
  created_at timestamptz not null default timezone('utc', now()),
  unique (vendor_id, operation_id)
);

create table if not exists public.vendor_price_change_batch_items (
  id uuid primary key default gen_random_uuid(),
  batch_id uuid not null references public.vendor_price_change_batches (id) on delete cascade,
  vendor_id uuid not null references public.vendors (id) on delete cascade,
  actor_user_id uuid references public.profiles (id) on delete set null,
  listing_id uuid not null references public.vendor_listings (id) on delete cascade,
  title text not null default '',
  old_price_ngwee bigint not null check (old_price_ngwee > 0),
  new_price_ngwee bigint not null check (new_price_ngwee > 0),
  warnings text[] not null default '{}'::text[],
  created_at timestamptz not null default timezone('utc', now()),
  unique (batch_id, listing_id)
);

create index if not exists vendor_price_change_batches_vendor_created_idx
  on public.vendor_price_change_batches (vendor_id, created_at desc);

create index if not exists vendor_price_change_batch_items_listing_created_idx
  on public.vendor_price_change_batch_items (listing_id, created_at desc);

alter table public.vendor_price_change_batches enable row level security;
alter table public.vendor_price_change_batches force row level security;
alter table public.vendor_price_change_batch_items enable row level security;
alter table public.vendor_price_change_batch_items force row level security;

revoke all on public.vendor_price_change_batches from public, anon, authenticated;
revoke all on public.vendor_price_change_batch_items from public, anon, authenticated;
grant select on public.vendor_price_change_batches to authenticated;
grant select on public.vendor_price_change_batch_items to authenticated;
grant select, insert, update, delete on public.vendor_price_change_batches to service_role;
grant select, insert, update, delete on public.vendor_price_change_batch_items to service_role;

create policy vendor_price_change_batches_owner_read
  on public.vendor_price_change_batches
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.vendors v
      where v.id = vendor_price_change_batches.vendor_id
        and v.owner_user_id = (select auth.uid())
    )
  );

create policy vendor_price_change_batch_items_owner_read
  on public.vendor_price_change_batch_items
  for select
  to authenticated
  using (
    exists (
      select 1
      from public.vendors v
      where v.id = vendor_price_change_batch_items.vendor_id
        and v.owner_user_id = (select auth.uid())
    )
  );

comment on table public.vendor_price_change_batches is
  'Audit header for vendor bulk price applies. Written only by apply_vendor_bulk_price; idempotent on (vendor_id, operation_id).';
comment on table public.vendor_price_change_batch_items is
  'Price history for bulk edits: one row per changed listing with old/new price, actor and batch id.';

create or replace function public.apply_vendor_bulk_price(
  p_vendor_id uuid,
  p_actor_user_id uuid,
  p_operation_id uuid,
  p_adjustment_kind text,
  p_adjustment_value integer,
  p_request_hash text,
  p_items jsonb
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_batch_id uuid;
  v_batch public.vendor_price_change_batches%rowtype;
  v_item jsonb;
  v_listing_id uuid;
  v_old bigint;
  v_new bigint;
  v_current bigint;
  v_status text;
  v_tiers jsonb;
  v_mode text;
  v_compare bigint;
  v_count integer := 0;
begin
  if p_items is null
     or jsonb_typeof(p_items) <> 'array'
     or jsonb_array_length(p_items) = 0
     or jsonb_array_length(p_items) > 200 then
    raise exception 'bulk_price_invalid_items' using errcode = 'BP004';
  end if;

  -- ON CONFLICT DO NOTHING waits for a concurrent in-flight twin to commit, so a
  -- double-submit resolves to exactly one applied batch and one replay.
  insert into public.vendor_price_change_batches
    (vendor_id, actor_user_id, operation_id, request_hash, adjustment_kind, adjustment_value,
     listing_count)
  values
    (p_vendor_id, p_actor_user_id, p_operation_id, p_request_hash, p_adjustment_kind,
     p_adjustment_value, jsonb_array_length(p_items))
  on conflict (vendor_id, operation_id) do nothing
  returning id into v_batch_id;

  if v_batch_id is null then
    select * into v_batch
    from public.vendor_price_change_batches
    where vendor_id = p_vendor_id and operation_id = p_operation_id;

    -- The hash covers the sorted listing ids, kind and value: a different request that
    -- reuses the operation_id is refused instead of getting someone else's result.
    if v_batch.request_hash <> p_request_hash then
      raise exception 'bulk_price_operation_reused' using errcode = 'BP003';
    end if;

    return jsonb_build_object(
      'batch_id', v_batch.id,
      'replay', true,
      'applied_count', v_batch.applied_count,
      'lines', coalesce((
        select jsonb_agg(
          jsonb_build_object(
            'listing_id', i.listing_id,
            'title', i.title,
            'old_price_ngwee', i.old_price_ngwee,
            'new_price_ngwee', i.new_price_ngwee,
            'warnings', to_jsonb(i.warnings)
          ) order by i.created_at, i.id)
        from public.vendor_price_change_batch_items i
        where i.batch_id = v_batch.id
      ), '[]'::jsonb)
    );
  end if;

  -- Fixed lock order (by listing id) so two overlapping batches cannot deadlock.
  for v_item in
    select value from jsonb_array_elements(p_items) order by value ->> 'listing_id'
  loop
    v_listing_id := (v_item ->> 'listing_id')::uuid;
    v_old := (v_item ->> 'old_price_ngwee')::bigint;
    v_new := (v_item ->> 'new_price_ngwee')::bigint;

    select vl.price_ngwee, vl.status, vl.price_tiers, vl.pricing_mode, vl.compare_at_ngwee
      into v_current, v_status, v_tiers, v_mode, v_compare
    from public.vendor_listings vl
    where vl.id = v_listing_id and vl.vendor_id = p_vendor_id
    for update;

    if not found then
      raise exception 'bulk_price_listing_not_found:%', v_listing_id using errcode = 'BP002';
    end if;
    if v_current <> v_old then
      raise exception 'bulk_price_stale:%', v_listing_id using errcode = 'BP001';
    end if;

    -- Re-check the guards under the row lock: the API checked an earlier read.
    if v_status not in ('draft', 'active', 'paused')
       or (v_tiers is not null and jsonb_typeof(v_tiers) = 'array' and jsonb_array_length(v_tiers) > 0)
       or v_mode <> 'fixed'
       or v_new <= 0
       or (v_compare is not null and v_compare <= v_new) then
      raise exception 'bulk_price_guard_failed:%', v_listing_id using errcode = 'BP005';
    end if;

    update public.vendor_listings
      set price_ngwee = v_new
      where id = v_listing_id and vendor_id = p_vendor_id;

    insert into public.vendor_price_change_batch_items
      (batch_id, vendor_id, actor_user_id, listing_id, title, old_price_ngwee, new_price_ngwee,
       warnings)
    values
      (v_batch_id, p_vendor_id, p_actor_user_id, v_listing_id,
       coalesce(v_item ->> 'title', ''), v_old, v_new,
       coalesce(array(select jsonb_array_elements_text(v_item -> 'warnings')), '{}'::text[]));

    v_count := v_count + 1;
  end loop;

  update public.vendor_price_change_batches
    set applied_count = v_count
    where id = v_batch_id;

  return jsonb_build_object(
    'batch_id', v_batch_id,
    'replay', false,
    'applied_count', v_count,
    'lines', coalesce((
      select jsonb_agg(
        jsonb_build_object(
          'listing_id', i.listing_id,
          'title', i.title,
          'old_price_ngwee', i.old_price_ngwee,
          'new_price_ngwee', i.new_price_ngwee,
          'warnings', to_jsonb(i.warnings)
        ) order by i.created_at, i.id)
      from public.vendor_price_change_batch_items i
      where i.batch_id = v_batch_id
    ), '[]'::jsonb)
  );
end;
$$;

revoke all on function public.apply_vendor_bulk_price(uuid, uuid, uuid, text, integer, text, jsonb)
  from public, anon, authenticated;
grant execute on function public.apply_vendor_bulk_price(uuid, uuid, uuid, text, integer, text, jsonb)
  to service_role;

comment on function public.apply_vendor_bulk_price(uuid, uuid, uuid, text, integer, text, jsonb) is
  'Atomic, idempotent vendor bulk price apply. All-or-nothing; replay on same (vendor, operation_id) returns the original result.';
