# Coordinator note — `vendor_type_views`

**Owner:** Claude (migrations + flag seed). **Implementers:** Grok Build PRs on `grok/*-b851`.

## Feature flag (seed, default OFF)

```sql
insert into public.feature_flags (flag, enabled, description)
values (
  'vendor_type_views',
  false,
  'Vendor app: business-type onboarding step, tailored home/nav, empty states and first-week checklists.'
)
on conflict (flag) do nothing;
```

Table + RLS already exist (`0008_config.sql`). No other migration in the vendor-type PR series.

## Persistence gap (follow-up migration)

Batch E stores the seller’s **UX business type** (`shop`, `wholesaler`, `service_provider`, `event_organiser`, `transporter`, `institution`).

- **Today:** `vendors.business_archetype` holds strategy archetypes (`market_trader`, `registered_retailer`, …) with a DB CHECK. The vendor app **maps** UX types onto those values for KYC/onboarding and keeps the canonical slug in **per-user localStorage** when the flag is on.
- **Not present:** there is no `vendors.vendor_business_type` (or settings jsonb) column for the six UX slugs. **Add a nullable `vendors.vendor_business_type text` column** with a CHECK on the six values, extend `/kyc/*` and `/vendor/orders/dashboard` to read/write it, then drop the localStorage shim.

Until that lands, transporter vs shop both map to overlapping archetypes — local preference is required for accurate nav when flag is on.
