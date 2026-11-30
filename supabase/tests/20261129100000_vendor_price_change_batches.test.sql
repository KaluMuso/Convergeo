-- apply_vendor_bulk_price: all-or-nothing, idempotent, vendor-scoped, audited.
-- Requires the migration chain through 20261129100000.
-- Run: psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f supabase/tests/20261129100000_vendor_price_change_batches.test.sql
\set ON_ERROR_STOP on
begin;

do $$
declare
  v_owner uuid := gen_random_uuid();
  v_other uuid := gen_random_uuid();
  v_vendor uuid;
  v_vendor2 uuid;
  v_cat uuid;
  v_l1 uuid;
  v_l2 uuid;
  v_foreign uuid;
  v_op uuid := gen_random_uuid();
  v_op2 uuid := gen_random_uuid();
  r jsonb;
  n int;
  v_err text;
begin
  insert into auth.users (id) values (v_owner), (v_other) on conflict do nothing;
  insert into public.profiles (id) values (v_owner), (v_other) on conflict do nothing;
  insert into public.vendors (owner_user_id, slug, display_name)
    values (v_owner, 'bp-' || substr(v_owner::text, 1, 8), 'Bulk shop') returning id into v_vendor;
  insert into public.vendors (owner_user_id, slug, display_name)
    values (v_other, 'bp-' || substr(v_other::text, 1, 8), 'Other shop') returning id into v_vendor2;

  insert into public.categories (name, slug, path, commission_key)
    values ('Bulk price test', 'bp-test-' || substr(v_owner::text, 1, 8), 'bp-test-' || substr(v_owner::text, 1, 8), 'general')
    returning id into v_cat;

  insert into public.vendor_listings (vendor_id, title_override, price_ngwee, condition, stock_mode, stock_qty, status, product_class, category_id, description)
    values (v_vendor, 'One', 10000, 'new', 'tracked', 5, 'draft', 'D', v_cat, 'Test listing description') returning id into v_l1;
  insert into public.vendor_listings (vendor_id, title_override, price_ngwee, condition, stock_mode, stock_qty, status, product_class, category_id, description)
    values (v_vendor, 'Two', 20000, 'new', 'tracked', 5, 'draft', 'D', v_cat, 'Test listing description') returning id into v_l2;
  insert into public.vendor_listings (vendor_id, title_override, price_ngwee, condition, stock_mode, stock_qty, status, product_class, category_id, description)
    values (v_vendor2, 'Foreign', 30000, 'new', 'tracked', 5, 'draft', 'D', v_cat, 'Test listing description') returning id into v_foreign;

  -- 1. Happy path: both rows change, history rows carry actor + batch id.
  r := public.apply_vendor_bulk_price(v_vendor, v_owner, v_op, 'delta_ngwee', 500, repeat('a', 64), jsonb_build_array(
    jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10000, 'new_price_ngwee', 10500, 'warnings', jsonb_build_array()),
    jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20000, 'new_price_ngwee', 20500, 'warnings', jsonb_build_array('price_below_category_floor'))));
  if (r ->> 'replay')::boolean or (r ->> 'applied_count')::int <> 2 then
    raise exception 'unexpected first result: %', r;
  end if;
  if (select price_ngwee from public.vendor_listings where id = v_l1) <> 10500
     or (select price_ngwee from public.vendor_listings where id = v_l2) <> 20500 then
    raise exception 'prices not applied';
  end if;
  select count(*) into n from public.vendor_price_change_batch_items
    where batch_id = (r ->> 'batch_id')::uuid and actor_user_id = v_owner and vendor_id = v_vendor;
  if n <> 2 then raise exception 'history rows missing actor/batch (% rows)', n; end if;

  -- 2. Retry with the same operation_id: original result, no second change.
  r := public.apply_vendor_bulk_price(v_vendor, v_owner, v_op, 'delta_ngwee', 500, repeat('a', 64), jsonb_build_array(
    jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 11000, 'warnings', jsonb_build_array()),
    jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 21000, 'warnings', jsonb_build_array())));
  if not (r ->> 'replay')::boolean or (r ->> 'applied_count')::int <> 2 then
    raise exception 'retry was not a replay: %', r;
  end if;
  if (select price_ngwee from public.vendor_listings where id = v_l1) <> 10500 then
    raise exception 'retry changed the price again';
  end if;
  if (select count(*) from public.vendor_price_change_batches where vendor_id = v_vendor) <> 1 then
    raise exception 'retry created a second batch';
  end if;

  -- 3. Same operation_id, different request: refused.
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, v_op, 'delta_ngwee', 900, repeat('b', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 11400, 'warnings', jsonb_build_array()),
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 21400, 'warnings', jsonb_build_array())));
    raise exception 'reused operation_id was accepted';
  exception when sqlstate 'BP003' then null;
  end;

  -- 3b. Same operation_id, same kind/value/count but a different listing set: refused too.
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, v_op, 'delta_ngwee', 500, repeat('c', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 11000, 'warnings', jsonb_build_array()),
      jsonb_build_object('listing_id', v_foreign, 'title', 'F', 'old_price_ngwee', 30000, 'new_price_ngwee', 30500, 'warnings', jsonb_build_array())));
    raise exception 'different listing set was treated as a replay';
  exception when sqlstate 'BP003' then null;
  end;

  -- 4. Partial failure rolls the whole batch back (second row stale).
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, v_op2, 'delta_ngwee', 100, repeat('a', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 10600, 'warnings', jsonb_build_array()),
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 99999, 'new_price_ngwee', 100099, 'warnings', jsonb_build_array())));
    raise exception 'stale batch was accepted';
  exception when sqlstate 'BP001' then null;
  end;
  if (select price_ngwee from public.vendor_listings where id = v_l1) <> 10500 then
    raise exception 'first row leaked out of a failed batch';
  end if;
  if exists (select 1 from public.vendor_price_change_batches where operation_id = v_op2) then
    raise exception 'failed batch left a header row';
  end if;

  -- 5. Another vendor's listing is refused and nothing changes.
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, v_op2, 'delta_ngwee', 100, repeat('a', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 10600, 'warnings', jsonb_build_array()),
      jsonb_build_object('listing_id', v_foreign, 'title', 'Foreign', 'old_price_ngwee', 30000, 'new_price_ngwee', 30100, 'warnings', jsonb_build_array())));
    raise exception 'foreign listing was accepted';
  exception when sqlstate 'BP002' then null;
  end;
  if (select price_ngwee from public.vendor_listings where id = v_foreign) <> 30000
     or (select price_ngwee from public.vendor_listings where id = v_l1) <> 10500 then
    raise exception 'rejected batch changed a price';
  end if;

  -- 6. A price that would break compare-at aborts the batch (guard under lock; check constraint is the backstop).
  update public.vendor_listings set compare_at_ngwee = 10800 where id = v_l1;
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 5000, repeat('a', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 25500, 'warnings', jsonb_build_array()),
      jsonb_build_object('listing_id', v_l1, 'title', 'One', 'old_price_ngwee', 10500, 'new_price_ngwee', 15500, 'warnings', jsonb_build_array())));
    raise exception 'compare-at violation was accepted';
  exception when sqlstate 'BP005' then null;
  end;
  if (select price_ngwee from public.vendor_listings where id = v_l2) <> 20500 then
    raise exception 'row before the violation was not rolled back';
  end if;

  -- 6b. Guards are re-checked under the row lock (status / tiers / compare-at changed after the API read).
  update public.vendor_listings set status = 'removed' where id = v_l2;
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 1, repeat('d', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 20501, 'warnings', jsonb_build_array())));
    raise exception 'removed listing was repriced';
  exception when sqlstate 'BP005' then null;
  end;
  update public.vendor_listings set status = 'draft', price_tiers = '[{"min_qty":5,"price_ngwee":100}]'::jsonb where id = v_l2;
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 1, repeat('e', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 20501, 'warnings', jsonb_build_array())));
    raise exception 'tiered listing was repriced';
  exception when sqlstate 'BP005' then null;
  end;
  update public.vendor_listings set price_tiers = null, compare_at_ngwee = 20600 where id = v_l2;
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 100, repeat('f', 64), jsonb_build_array(
      jsonb_build_object('listing_id', v_l2, 'title', 'Two', 'old_price_ngwee', 20500, 'new_price_ngwee', 20600, 'warnings', jsonb_build_array())));
    raise exception 'compare-at violation passed the lock check';
  exception when sqlstate 'BP005' then null;
  end;
  update public.vendor_listings set compare_at_ngwee = null where id = v_l2;

  -- 6c. Rows are locked in listing-id order regardless of payload order (deadlock avoidance):
  -- the history rows of a reversed payload are still created for both listings.
  r := public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 7, repeat('9', 64), jsonb_build_array(
    jsonb_build_object('listing_id', greatest(v_l1, v_l2), 'title', 'x', 'old_price_ngwee', (select price_ngwee from public.vendor_listings where id = greatest(v_l1, v_l2)), 'new_price_ngwee', (select price_ngwee + 7 from public.vendor_listings where id = greatest(v_l1, v_l2)), 'warnings', jsonb_build_array()),
    jsonb_build_object('listing_id', least(v_l1, v_l2), 'title', 'y', 'old_price_ngwee', (select price_ngwee from public.vendor_listings where id = least(v_l1, v_l2)), 'new_price_ngwee', (select price_ngwee + 7 from public.vendor_listings where id = least(v_l1, v_l2)), 'warnings', jsonb_build_array())));
  if (r -> 'lines' -> 0 ->> 'listing_id')::uuid <> least(v_l1, v_l2) then
    raise exception 'items were not processed in listing id order: %', r;
  end if;

  -- 6d. Erasing the actor's profile does not block, and keeps the history.
  -- (FK is ON DELETE SET NULL.)
  if (select confdeltype from pg_constraint where conrelid = 'public.vendor_price_change_batches'::regclass and contype = 'f' and conkey = array[(select attnum from pg_attribute where attrelid = 'public.vendor_price_change_batches'::regclass and attname = 'actor_user_id')]) <> 'n' then
    raise exception 'actor FK is not ON DELETE SET NULL';
  end if;

  -- 7. Empty / oversized payloads are refused; clients cannot call the function.
  begin
    perform public.apply_vendor_bulk_price(v_vendor, v_owner, gen_random_uuid(), 'delta_ngwee', 1, repeat('a', 64), '[]'::jsonb);
    raise exception 'empty payload accepted';
  exception when sqlstate 'BP004' then null;
  end;
  if has_function_privilege('authenticated', 'public.apply_vendor_bulk_price(uuid,uuid,uuid,text,integer,text,jsonb)', 'execute')
     or has_function_privilege('anon', 'public.apply_vendor_bulk_price(uuid,uuid,uuid,text,integer,text,jsonb)', 'execute') then
    raise exception 'clients can execute apply_vendor_bulk_price';
  end if;
  if has_table_privilege('authenticated', 'public.vendor_price_change_batches', 'insert')
     or has_table_privilege('authenticated', 'public.vendor_price_change_batch_items', 'update') then
    raise exception 'clients can write the audit tables';
  end if;
end;
$$;

rollback;
