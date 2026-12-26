-- A delivery order marked "ready" is waiting for a rider, not for the buyer to collect it,
-- but its bell notice said "ready for pickup. Open it to see your pickup code"
-- (order_status_changed -> ready, both kinds of order). Only the helper that writes the
-- row changes: it now reads the order's own fulfilment and picks the delivery wording.
-- Rows already written are left as they are.
--
-- Rollback: create or replace private.in_app_for_order from
-- 20261113130000_in_app_notifications.sql (rows of type order_ready_delivery stay readable).

create or replace function private.in_app_for_order(
  p_order_id uuid,
  p_type text,
  p_notify_customer boolean,
  p_notify_vendor boolean
)
returns void
language plpgsql
security definer
set search_path = public, private
as $$
declare
  v_customer uuid;
  v_vendor_owner uuid;
  v_fulfilment text;
  v_params jsonb;
  v_type text := p_type;
begin
  if p_order_id is null then
    return;
  end if;
  select o.customer_id, v.owner_user_id, o.fulfilment
    into v_customer, v_vendor_owner, v_fulfilment
  from public.orders o
  left join public.vendors v on v.id = o.vendor_id
  where o.id = p_order_id;
  if not found then
    return;
  end if;
  if v_type = 'order_ready_pickup' and v_fulfilment = 'delivery' then
    v_type := 'order_ready_delivery';
  end if;
  v_params := jsonb_build_object('ref', private.in_app_short_ref(p_order_id));
  if p_notify_customer then
    perform private.enqueue_in_app_notification(
      v_customer, 'customer', v_type, v_params,
      '/account/orders/' || p_order_id::text, v_type || ':' || p_order_id::text
    );
  end if;
  if p_notify_vendor then
    perform private.enqueue_in_app_notification(
      v_vendor_owner, 'vendor', v_type, v_params,
      '/orders/' || p_order_id::text, v_type || ':' || p_order_id::text
    );
  end if;
end;
$$;

revoke all on function private.in_app_for_order(uuid, text, boolean, boolean)
  from public, anon, authenticated;
