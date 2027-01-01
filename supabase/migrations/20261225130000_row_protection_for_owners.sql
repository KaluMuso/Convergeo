-- Row policies apply to table owners too, on the remaining non-payment tables (#1640).
--
-- Every other table already has FORCE ROW LEVEL SECURITY. Without it a session that owns
-- the table skips the row policies. The rate-limit scope list also gets row security
-- itself; it has no policy, so only roles that bypass row security can read it.
--
-- Server paths keep working: service_role, and postgres on hosted Supabase (which owns the
-- tables and the SECURITY DEFINER functions that use them), both have BYPASSRLS. A database
-- where the owner lacks BYPASSRLS would need explicit policies for those functions.
--
-- The three door_payment tables are not here; they change with the other payment tables.
-- tests/rls/test_force_rls_everywhere.py checks every table, including later ones.
--
-- Additive and idempotent. Reversal: `alter table <name> no force row level security`, and
-- `alter table private.rate_counter_scope_manifest disable row level security`.

alter table public.translation_overrides force row level security;
alter table public.vendor_plans force row level security;
alter table public.vendor_plan_assignments force row level security;
alter table public.vendor_plan_overrides force row level security;
alter table public.product_images force row level security;
alter table public.whatsapp_otp_attempts force row level security;
alter table public.whatsapp_inbound_messages force row level security;
alter table otp_replay.otp_delivery_replay force row level security;

alter table private.rate_counter_scope_manifest enable row level security;
alter table private.rate_counter_scope_manifest force row level security;
