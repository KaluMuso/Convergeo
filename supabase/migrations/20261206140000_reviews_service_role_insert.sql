-- Fix: review submit failed for every customer ("We couldn't send your review").
-- The API inserts reviews with the service-role client; auth.uid() is NULL there, so
-- validate_review_verified_purchase raised 'review author must be the order customer'.
-- The API already checks purchaser + status; keep the order/status gates for everyone and
-- skip only the auth.uid() ownership check for service_role (same pattern as 0002/0003/0005).
-- Reversible: re-apply the 0007_trust_ops definition of this function.
create or replace function public.validate_review_verified_purchase()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  order_customer_id uuid;
  order_status text;
  jwt_role text := coalesce(auth.jwt() ->> 'role', '');
begin
  if session_user in ('postgres', 'supabase_admin') then
    return new;
  end if;

  select o.customer_id, o.status
  into order_customer_id, order_status
  from public.order_items oi
  join public.orders o on o.id = oi.order_id
  where oi.id = new.order_item_id;

  if order_customer_id is null then
    raise exception 'order_item not found for review';
  end if;

  if order_status not in ('delivered', 'completed') then
    raise exception 'review requires delivered or completed order (status=%)', order_status;
  end if;

  if jwt_role <> 'service_role'
     and order_customer_id is distinct from auth.uid() then
    raise exception 'review author must be the order customer';
  end if;

  return new;
end;
$$;
