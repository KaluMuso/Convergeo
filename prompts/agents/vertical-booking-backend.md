# Vertical booking backend (`cursor/booking-backend`)

**Status:** queued — implement after **V1** (`cursor/vertical-shell-v1`) and **V7** (`cursor/vertical-flags-v7`) land.

Authoritative product defaults: `docs/ops/vertical-experiences-king-decisions.md` (King, 2026-12-11).

## Locked decisions

- Salon booking **requests expire after 4 hours** (not 24h).
- **No payment**, **no deposits**, **no recurring lessons**.
- Gate behind `booking_slots_live` (default OFF; fail closed).
- **No Mobbin** — UI mockups come from Claude Design later.

## Scope (when started)

- Migration + API for bookable service slots and request lifecycle with guarded expiry sweeper.
- Integer timestamps; idempotent cron/internal route for expiry.
- Tests: expiry boundary (4h), no money paths, flag off → 404.

## Do not

- Add Lenco/checkout/deposit flows for bookings.
- Implement recurring lesson series.
