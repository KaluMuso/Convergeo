-- Admin presentation for service and event taxonomy rows (slug-keyed trees).
-- Product categories stay on public.category_presentations (uuid FK, #1057).
--
-- Additive only: one new table, reuses is_valid_category_copy from #1057.
--
-- Access model: service-role only (RLS enabled + forced, client grants revoked).
-- Public read via GET /categories/{services,events}/presentation (cached); degrades
-- to an empty list when this table is missing.
--
-- Down (manual, reversible):
--   drop table if exists public.taxonomy_slug_presentations;

create table public.taxonomy_slug_presentations (
  umbrella public.taxonomy_umbrella not null,
  category_slug text not null,
  icon_public_id text check (
    icon_public_id is null
    or (icon_public_id ~ '^[A-Za-z0-9_./-]{1,255}$' and icon_public_id !~ '\.\.')
  ),
  banner_public_id text check (
    banner_public_id is null
    or (banner_public_id ~ '^[A-Za-z0-9_./-]{1,255}$' and banner_public_id !~ '\.\.')
  ),
  banner_title_i18n jsonb not null default '{}'::jsonb
    check (public.is_valid_category_copy(banner_title_i18n, 60)),
  banner_description_i18n jsonb not null default '{}'::jsonb
    check (public.is_valid_category_copy(banner_description_i18n, 160)),
  updated_by uuid,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  constraint taxonomy_slug_presentations_umbrella_check
    check (umbrella in ('service', 'event')),
  constraint taxonomy_slug_presentations_pkey primary key (umbrella, category_slug)
);

create trigger taxonomy_slug_presentations_set_updated_at
  before update on public.taxonomy_slug_presentations
  for each row execute function public.set_updated_at();

alter table public.taxonomy_slug_presentations enable row level security;
alter table public.taxonomy_slug_presentations force row level security;
revoke all on public.taxonomy_slug_presentations from public, anon, authenticated;
grant select, insert, update, delete on public.taxonomy_slug_presentations to service_role;

comment on table public.taxonomy_slug_presentations is
  'Admin-edited icon/banner/copy for service_categories and event_categories (slug keys). Service role only.';