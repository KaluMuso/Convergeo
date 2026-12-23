# Batch L — admin payouts list (gap)

Item 1 targets a **view-only payouts list** alongside orders, vendors (KYC queue), listings (inventory oversight), disputes, and support.

As of this branch there is **no** `apps/admin` route or `GET /admin/...` API that returns a paginated payout queue for operators. Existing payout surfaces:

- Vendor app `GET /vendor/payouts` (vendor-scoped)
- Dashboard tile `payout_liabilities` aggregate on `GET /admin/dashboard`
- Internal jobs `POST /internal/payouts/*` (not for UI listing)

**Follow-up:** add a read-only admin payouts list endpoint + nav item, then wire the shared `admin-list-kit` the same way as disputes/KYC.
