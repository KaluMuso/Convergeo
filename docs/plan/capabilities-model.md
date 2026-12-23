# Capabilities model: "one business, many capabilities"

**Status:** direction approved by King, 19 Dec 2026. **No refactor now.** This page maps the
target model to code that already exists, so later work can extend it instead of restarting.

**Input:** Grok Bot's reviewed business-types workbook (43 types, 12 modules, top 5). It is
input only. Where it disagrees with our locked decisions, the decisions win (section 5).

## 1. The model

One verified legal entity (PACRA, TPIN, KYC, one payout method) can switch on any number of
**capabilities**. A shop, a salon with a retail corner, a lodge with a hall and events, a church
with a bookshop: one business, one dashboard, a set of capabilities.

- **Core shell, always on:** home, unified orders and bookings inbox, wallet and payouts,
  KYC and licences, notifications, support and disputes.
- **Capability tabs:** each appears only when the capability is on and its gate (KYC tier,
  licence, flag) is passed. No dead tabs.
- **Business type (PRs #1684, #1695) is a presentation layer on top.** It picks the home
  card, nav order and empty-state copy for the common case. It does not switch capabilities
  on or off. Today it is derived from `vendors.business_archetype`; later it can become a
  default capability set.

## 2. The 12 modules mapped to what exists

Status key: **Live** = works in the pilot. **Built, off** = code exists, flag or gate off.
**Partial** = some pieces exist. **Not built** = nothing yet. Paths are starting points to
verify, not an audit.

| #   | Capability                             | Status     | Existing code and flags                                                                                                                                                                                                                          | Gap                                                                                    |
| --- | -------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------- |
| 1   | Catalog products                       | Live       | `routers/products.py`, `vendor_listings*.py`, `vendor_listing_variants.py`, `catalog.py`, `cart.py`, `checkout*.py`; vendor `listings/`, `orders/`                                                                                               | Serial/IMEI capture, warranty card (electronics)                                       |
| 2   | Wholesale / B2B tiers and MOQ          | Built, off | Supplies tier (D4: 3%), T2 Verified Business (D-tiers), `routers/business.py` (apply, status), vendor `businesses/`; flag `business_buyers` (customer, fail-open); wholesale prices are deliberately kept out of every customer catalog endpoint | A buyer-gated wholesale catalog endpoint (needs design and King's word), reorder lists |
| 3   | RFQ / custom quotes                    | Built, off | `routers/rfq.py`, `rfq_engagement.py`, `quotes.py`; vendor `rfq/`; flags `rfq`, `services_live`                                                                                                                                                  | Quote-to-order conversion polish                                                       |
| 4   | Time-slot bookings                     | Partial    | `service_booking.py`, `service_packages.py`, `services_listings.py`, vendor `services/`; flags `services`, `services_live`                                                                                                                       | Per-staff slot calendar, reminder templates                                            |
| 5   | On-site / field jobs                   | Built, off | `jobs.py`, `job_completion.py`, `internal_job_jobs.py`; vendor `jobs/`; `services_live`                                                                                                                                                          | Zones, before/after photos                                                             |
| 6   | Event ticketing and check-in           | Built, off | `ticket_types.py`, `ticket_verify.py`, `ticket_scan_sync.py`, `ticket_wallet.py`, `organiser_*.py`, `events_public.py`; vendor `events/`, `scan/`; flag `events_live`                                                                            | Offline gate scanner; staging E2E with `events_live` ON (O1)                           |
| 7   | Date-range rentals                     | Partial    | Service archetype `rental` and `accommodation` (`schemas/service_archetypes.py`, migration `20261128090000`); design in `service-type-templates.md`                                                                                              | Availability calendar, handover log, damage hold                                       |
| 8   | Digital downloads / licences           | Not built  | none                                                                                                                                                                                                                                             | Everything                                                                             |
| 9   | Made-to-order, deposits and milestones | Not built  | Single-release escrow only; `orders/state.py` is the guarded state machine to extend                                                                                                                                                             | Staged escrow engine (money review gate)                                               |
| 10  | Subscriptions / standing orders        | Not built  | Vendor plan billing exists (`vendor_plan.py`, `services/vendor_plans/billing.py`), which is the vendor's own subscription, not buyers'                                                                                                           | Recurring buyer charges                                                                |
| 11  | Delivery / fleet dispatch              | Built, off | `internal_dispatch.py`, `admin_dispatch.py`, `admin_logistics.py`, `internal_logistics.py`, `vendor_delivery.py`; manual dispatch is the pilot lane                                                                                              | Rider app, zone batching                                                               |
| 12  | Regulated directory / lead-gen         | Built, off | `directory.py`, `enquiries.py`; directory tab (D-scope)                                                                                                                                                                                          | Consent-based lead capture for institutions                                            |

Other pieces the model leans on, all existing: multi-branch businesses
(`20261117000000_multi_branch_businesses.sql`, `vendor_branches.py`), configurable admin roles
(`20261009100000`), vendor licences (`vendor_licences.py`, `vendor_tax_ids.py`), invoices
(`invoices.py`), bundles and offers (`vendor_offers.py`, flag `bundles`), coupons (flag `coupons`).

**Staff roles:** multi-branch businesses already have a `vendor_business_staff` table and staff
seat limits (`20261117000000_multi_branch_businesses.sql`). What is not confirmed is
per-role views (cashier, stylist, usher, rider) in the vendor app. Check this before
promising hybrid businesses; it is the likely first structural gap.

## 3. Capability flags (current names)

Customer or platform flags in `feature_flags`: `services`, `services_live`, `events_live`,
`rfq`, `supplies`, `business_buyers`, `coupons`, `bundles`, `clips`, `wishlist`,
`vendor_imports`, `vendor_collections`, `vendor_bulk_price`, `ask_vergeo`. Vendor-side flags are
batched in `apps/vendor/lib/route-capabilities.ts`. Business types add `vendor_business_types`
(#1684, default off). **Proposal, not built:** when the refactor happens, a per-vendor
`vendor_capabilities` set gates tabs, with these platform flags as the global kill switches.

## 4. Pilot scope (King, 19 Dec 2026, 22:47 Lusaka; replaces the earlier "next six months" list)

The pilot is these five, in one Lusaka area:

1. **Stationery, books and school supplies.** Module 1 plus bundles (school lists) and reorder.
2. **Electronics and solar.** Module 1 plus serial capture and warranty card; solar install
   later via module 4 or 5.
3. **Wholesale.** Module 2: business-buyer verification, B2B invoice with buyer TPIN, reorder rail.
   The home "Wholesale & bulk" rail (#1692) is only the entry point.
4. **Events.** Module 6 (ticketing) must be **pilot-ready**: fix #1662 first, then a light gate scanner.
5. **Beauty services.** Module 4 (booking) and RFQ (module 3) must be **pilot-ready**, with the
   retail add-on from module 1.

**Services (RFQ and booking) and events (ticketing) must work end to end on staging with their
flags on**, target Sunday 20 Dec 18:00, with a test report. The flags involved are
`services_live`, `events_live`, the business-home flags (`business_home_events`,
`business_home_services`) and `event_organiser_advance` as needed. King switches the prod flags
himself after that.

**Ordinary product categories, no special build:** household cleaning, phone accessories, light
hardware, clothing and uniforms are welcome as normal catalog categories under module 1. They
need no capability work.

Deferred on purpose (unchanged): hot food, pharmacy, real estate, whole cars, cross-border runners, BNPL
and gift cards. Revisit after the above, each needing its own decision.

## 5. Corrections to the workbook (decisions win)

- **Payout minimum is K300, not K150.** Source: `services/api/app/services/payouts/policy.py`
  (`payout_threshold_ngwee` = 30000). The K8.50 fee figure matches (`payout_transfer_fee_ngwee` = 850).
  Both live in `platform_config`.
- **D35 stands.** WAHA is barred for customer-facing and transactional use. Two narrow
  exceptions only: verified-vendor product intake (inbound, 1:1, flag `waha_vendor_intake`)
  and posting to the Convergeo WhatsApp Channel (amendment A, flag-gated). Everything
  transactional, including any booking reminders, uses the official Cloud API.
- **No tax figures here.** The workbook's ZRA rates, thresholds and regulator claims are
  unverified and are deliberately not copied. VAT stays off at launch with the VSDC seam
  (see CLAUDE.md). Any tax content needs a source and sign-off before it goes in a doc or the UI.
- **Pricing-model "LIVE/Built" labels in the workbook were not all checked.** Use the table in
  section 2, which reflects the repo, and re-verify a row before building on it.

## 6. Rules for any future capability work

- Additive migrations only; money, escrow and state machines go through the guarded
  functions and a money review gate (milestone escrow, subscriptions, damage holds).
- New capabilities ship behind a flag, default off, with failure-path tests.
- All new copy uses i18n keys, "Mobile Money" never "MoMo".
- One capability per small PR; do not bundle with the business-type presentation work.
