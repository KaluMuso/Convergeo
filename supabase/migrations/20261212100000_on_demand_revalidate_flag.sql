-- On-demand ISR revalidate (F1–F3). Default OFF until pilot testing.
insert into public.feature_flags (flag, enabled, description)
values (
  'on_demand_revalidate',
  false,
  'Customer ISR on-demand revalidate + API producer refresh after listing changes'
)
on conflict (flag) do nothing;