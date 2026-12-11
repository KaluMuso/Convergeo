-- AI listing assist: optional catalog duplicate hints + listing pre-check flags (admin review only).
--
-- Additive only. Down (manual):
--   delete from public.feature_flags where flag in ('ai_catalog_duplicate_check', 'ai_listing_precheck');
--   drop function if exists public.catalog_duplicate_candidates(text, uuid, extensions.vector, uuid, int);
--   drop table if exists public.ai_listing_review_flags;

insert into public.feature_flags (flag, enabled, description)
values
  (
    'ai_catalog_duplicate_check',
    false,
    'Admin hint: pg_trgm + embedding similarity against canonical products at catalog-proposal time. No auto-merge.'
  ),
  (
    'ai_listing_precheck',
    false,
    'Admin review flags for listing photo mismatch, price anomaly, fake compare-at, and banned keywords. Never blocks publish.'
  )
on conflict (flag) do nothing;

create table public.ai_listing_review_flags (
  id uuid primary key default gen_random_uuid(),
  flag_kind text not null check (
    flag_kind in (
      'duplicate_hint',
      'photo_mismatch',
      'price_anomaly',
      'fake_compare_at',
      'banned_keyword'
    )
  ),
  status text not null default 'open' check (status in ('open', 'dismissed', 'actioned')),
  vendor_id uuid references public.vendors (id) on delete set null,
  product_id uuid references public.products (id) on delete set null,
  listing_id uuid references public.vendor_listings (id) on delete set null,
  summary text not null,
  detail jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  reviewed_at timestamptz,
  reviewed_by uuid
);

create index ai_listing_review_flags_status_created_idx
  on public.ai_listing_review_flags (status, created_at desc);

create index ai_listing_review_flags_listing_idx
  on public.ai_listing_review_flags (listing_id)
  where listing_id is not null;

create index ai_listing_review_flags_product_idx
  on public.ai_listing_review_flags (product_id)
  where product_id is not null;

create trigger ai_listing_review_flags_set_updated_at
  before update on public.ai_listing_review_flags
  for each row execute function public.set_updated_at();

alter table public.ai_listing_review_flags enable row level security;
alter table public.ai_listing_review_flags force row level security;
revoke all on public.ai_listing_review_flags from public, anon, authenticated;
grant select, insert, update on public.ai_listing_review_flags to service_role;

comment on table public.ai_listing_review_flags is
  'AI-assisted moderation hints for admins. Informational only: nothing here publishes, prices, or merges catalog rows.';

-- Hybrid duplicate candidates for a proposed catalog name (trgm + optional embedding).
create or replace function public.catalog_duplicate_candidates(
  p_query text,
  p_category_id uuid,
  p_embedding extensions.vector(384) default null,
  p_exclude_product_id uuid default null,
  p_limit int default 5
)
returns table (
  product_id uuid,
  name text,
  brand text,
  slug text,
  status text,
  trgm_score double precision,
  vector_score double precision,
  combined_score double precision
)
language sql
stable
security definer
set search_path = public, extensions
as $$
  select
    p.id as product_id,
    p.name,
    p.brand,
    p.slug,
    p.status,
    greatest(
      similarity(p.name, p_query),
      similarity(coalesce(p.brand, ''), coalesce(p_query, ''))
    )::double precision as trgm_score,
    case
      when p_embedding is not null and sd.embedding is not null
        then greatest(0::double precision, 1::double precision - (sd.embedding <=> p_embedding))
      else 0::double precision
    end as vector_score,
    (
      0.45 * greatest(
        similarity(p.name, p_query),
        similarity(coalesce(p.brand, ''), coalesce(p_query, ''))
      )
      + 0.55 * case
          when p_embedding is not null and sd.embedding is not null
            then greatest(0::double precision, 1::double precision - (sd.embedding <=> p_embedding))
          else 0::double precision
        end
    )::double precision as combined_score
  from public.products p
  left join public.search_documents sd
    on sd.entity_kind = 'product'
   and sd.entity_id = p.id
  where p.status in ('active', 'pending_moderation')
    and (p_category_id is null or p.category_id = p_category_id)
    and (p_exclude_product_id is null or p.id <> p_exclude_product_id)
    and (
      p.name % p_query
      or coalesce(p.brand, '') % p_query
      or (
        p_embedding is not null
        and sd.embedding is not null
        and (sd.embedding <=> p_embedding) < 0.42
      )
    )
  order by combined_score desc
  limit greatest(1, least(coalesce(p_limit, 5), 20));
$$;

revoke all on function public.catalog_duplicate_candidates(text, uuid, extensions.vector, uuid, int)
  from public, anon, authenticated;
grant execute on function public.catalog_duplicate_candidates(text, uuid, extensions.vector, uuid, int)
  to service_role;