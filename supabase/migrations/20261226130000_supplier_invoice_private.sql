-- Private supplier invoice photo (King, 25 Dec 2026): a shop that sells a real
-- brand can add its supplier invoice. Only a full admin can open the picture,
-- and every open is written to audit_log by the API before a link is made.
--
-- The file lives in the existing PRIVATE kyc-docs bucket under
-- supplier-invoices/{vendor_id}/. This table only keeps the path and a receipt.
-- No client role can read or write it: RLS is on with no policies, and table
-- grants are removed. The API uses the service role.
--
-- A vendor with a stored photo cannot be deleted until the photo is removed
-- from storage first (on delete restrict), so no file is left behind with its
-- path lost.
--
-- Upload is behind the supplier_invoice_upload flag, seeded OFF (fail closed).
--
-- Rollback (additive only, so not needed to go back):
--   delete from public.feature_flags where flag = 'supplier_invoice_upload';
--   drop table public.vendor_supplier_invoices;  -- only after emptying the files

create table if not exists public.vendor_supplier_invoices (
  id uuid primary key default gen_random_uuid(),
  vendor_id uuid not null references public.vendors (id) on delete restrict,
  storage_path text not null unique,
  brand_note text check (brand_note is null or char_length(brand_note) <= 200),
  status text not null default 'received' check (status in ('received')),
  created_at timestamptz not null default now()
);

create index if not exists vendor_supplier_invoices_vendor_idx
  on public.vendor_supplier_invoices (vendor_id, created_at desc);

alter table public.vendor_supplier_invoices enable row level security;
alter table public.vendor_supplier_invoices force row level security;

revoke all on public.vendor_supplier_invoices from anon, authenticated;
grant select, insert on public.vendor_supplier_invoices to service_role;

comment on table public.vendor_supplier_invoices is
  'Private supplier invoice photos. Service role only. Opened by full admins through the API, every open audited.';

insert into public.feature_flags (flag, enabled, description) values
  ('supplier_invoice_upload', false,
   'Lets a shop add a private supplier invoice photo. Only full admins can open it.')
on conflict (flag) do nothing;
