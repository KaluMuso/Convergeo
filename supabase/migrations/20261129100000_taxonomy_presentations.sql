-- Service and event category presentation (icon, banner, banner copy).
--
-- Product umbrellas keep using public.category_presentations (uuid FK to categories).
-- Additive only: one new table reusing is_valid_category_copy.
--
-- Down (manual, reversible):
--   drop table if exists public.taxonomy_presentations;

create table public.taxonomy_presentations (
  umbrella public.taxonomy_umbrella not null,
  node_id text not null,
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
  primary key (umbrella, node_id),
  constraint taxonomy_presentations_service_event_only
    check (umbrella in ('service', 'event'))
);

create trigger taxonomy_presentations_set_updated_at
  before update on public.taxonomy_presentations
  for each row execute function public.set_updated_at();

alter table public.taxonomy_presentations enable row level security;
alter table public.taxonomy_presentations force row level security;
revoke all on public.taxonomy_presentations from public, anon, authenticated;
grant select, insert, update, delete on public.taxonomy_presentations to service_role;

comment on table public.taxonomy_presentations is
  'Admin-edited service/event category icon/banner and per-locale banner copy. Service role only.';