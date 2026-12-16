-- ZRA: vendor TPIN (legal entity) + optional per-order Smart Invoice number.
--
-- vendor_businesses.tpin: the seller's 10-digit ZRA Taxpayer Identification Number, typed by
-- the owning vendor and printed on the customer's payment receipt. tpin_verified_at is
-- reserved for a future admin/ZRA verification and is never set by the vendor.
-- orders.seller_smart_invoice_no: optional number of the ZRA Smart Invoice the SELLER issued
-- for this sale, entered by that order's vendor. It is informational (not a state change).
--
-- RLS: no new policy is needed or added. authenticated has SELECT only on vendor_businesses
-- (owner/admin) and no vendor UPDATE policy exists on orders, so only the service-role vendor
-- API (which checks the caller owns the row) can write these columns.
--
-- Every change is audit-logged by trigger in the same transaction (same pattern as
-- 20261128120000). Actor = signed-in user when there is one, else the owning vendor.
--
-- Additive only. Reversible:
--   drop trigger if exists orders_audit_smart_invoice_no on public.orders;
--   drop trigger if exists vendor_businesses_audit_tpin on public.vendor_businesses;
--   drop function if exists public.audit_order_smart_invoice_no();
--   drop function if exists public.audit_vendor_business_tpin();
--   alter table public.orders drop column if exists seller_smart_invoice_no_set_at,
--     drop column if exists seller_smart_invoice_no;
--   alter table public.vendor_businesses drop column if exists tpin_verified_at,
--     drop column if exists tpin;

alter table public.vendor_businesses
  add column if not exists tpin text,
  add column if not exists tpin_verified_at timestamptz;

-- Permissive at the DB (digits only); the API enforces exactly 10 digits until ZRA confirms.
alter table public.vendor_businesses
  add constraint vendor_businesses_tpin_digits
  check (tpin is null or tpin ~ '^[0-9]{6,15}$');

alter table public.orders
  add column if not exists seller_smart_invoice_no text,
  add column if not exists seller_smart_invoice_no_set_at timestamptz;

alter table public.orders
  add constraint orders_seller_smart_invoice_no_len
  check (seller_smart_invoice_no is null
         or char_length(btrim(seller_smart_invoice_no)) between 1 and 64);

comment on column public.vendor_businesses.tpin is
  'Seller ZRA TPIN (digits). Set by the owning vendor via the API; printed on receipts.';
comment on column public.orders.seller_smart_invoice_no is
  'Optional ZRA Smart Invoice number issued by the seller for this order (vendor-entered).';

create or replace function public.audit_vendor_business_tpin()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if new.tpin is distinct from old.tpin then
    insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
    values (
      coalesce(auth.uid(), new.owner_user_id),
      'vendor.tpin.update',
      'vendor_business',
      new.id,
      jsonb_build_object('tpin', old.tpin),
      jsonb_build_object('tpin', new.tpin)
    );
  end if;
  return new;
end;
$$;

create or replace function public.audit_order_smart_invoice_no()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_owner uuid;
begin
  if new.seller_smart_invoice_no is distinct from old.seller_smart_invoice_no then
    select owner_user_id into v_owner from public.vendors where id = new.vendor_id;
    insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
    values (
      coalesce(auth.uid(), v_owner),
      'order.smart_invoice_no.update',
      'order',
      new.id,
      jsonb_build_object('seller_smart_invoice_no', old.seller_smart_invoice_no),
      jsonb_build_object('seller_smart_invoice_no', new.seller_smart_invoice_no)
    );
  end if;
  return new;
end;
$$;

revoke execute on function public.audit_vendor_business_tpin() from public, anon, authenticated;
revoke execute on function public.audit_order_smart_invoice_no() from public, anon, authenticated;

drop trigger if exists vendor_businesses_audit_tpin on public.vendor_businesses;
create trigger vendor_businesses_audit_tpin
  after update of tpin on public.vendor_businesses
  for each row execute function public.audit_vendor_business_tpin();

drop trigger if exists orders_audit_smart_invoice_no on public.orders;
create trigger orders_audit_smart_invoice_no
  after update of seller_smart_invoice_no on public.orders
  for each row execute function public.audit_order_smart_invoice_no();
