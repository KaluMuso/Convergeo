# Batch Q5 — customer route performance budgets

Measured on branch `cursor/batch-q5-customer-budgets-eae2` with `pnpm --filter customer build` and `scripts/ci/bundle-guard.mjs` (gzip sum of per-route JS chunks; ceiling **150 KB gz**).

## First-load JS (KB gz)

| Route                            | Before | After |    Δ |
| -------------------------------- | -----: | ----: | ---: |
| Home `/{locale}`                 |  146.7 | 145.5 | −1.2 |
| Category `/{locale}/c/[...slug]` |  146.8 | 144.1 | −2.7 |
| Product `/{locale}/p/[slug]`     |  149.5 | 148.5 | −1.0 |
| Events `/{locale}/events`        |  130.3 | 130.1 | −0.2 |
| Services `/{locale}/services`    |  122.8 | 123.4 | +0.6 |
| Cart `/{locale}/cart`            |  119.2 | 119.2 |    0 |

Snapshots: `batch-q5-bundle-before.json` (master @ build time) and `batch-q5-bundle-after.json` in this folder.

## Lighthouse (production targets)

CLAUDE.md targets: mobile **Perf ≥ 90**, **LCP ≤ 2.5 s** on Fast-3G / 360×740 (see `lighthouserc.json` → `vergeo.lighthouse.productionTargets`). Full LHCI needs the disposable CI perf harness (Supabase + API fixture); this batch focused on first-load JS headroom. Re-run after merge via the **Bundle, image lint & Lighthouse** workflow on the PR.

## Changes

- Deferred PLP facet sidebar and mobile filter drawer (`lazy-plp-facets.tsx`).
- Deferred home recently-viewed rail and back-to-top (`lazy-home-extras.tsx`, shared `lazy-back-to-top.tsx`).
- Deferred PDP details tabs (`lazy-pdp-details-tabs.tsx`) — gallery / buy box stay on the critical path for LCP.
