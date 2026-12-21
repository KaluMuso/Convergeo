# Vendor shell Lighthouse @ 360px (S1)

Five signed-in vendor routes at **360×740**, Fast-3G throttle profile (same emulation as `lighthouserc.json`).

| Route     | Path             |
| --------- | ---------------- |
| Home      | `/en`            |
| Orders    | `/en/orders`     |
| Listings  | `/en/listings`   |
| New event | `/en/events/new` |
| Jobs      | `/en/jobs`       |

## Capture

The scripted Lighthouse runner was dropped from the T2 train (Codex kept finding gaps in an untested local-only tool). Run Lighthouse by hand against the signed-in vendor routes above, using the harness session from `docs/ops/screenshots/harness/README.md`, and store reports under `docs/ops/lighthouse-vendor-layout-360/{before|after}/`.

## Overflow check

The Playwright overflow spec was dropped from the T2 train (Codex kept finding gaps in an untested local-only harness). Layout classes are pinned by `apps/vendor/app/[locale]/_components/vendor-layout-360.test.tsx`; check overflow by hand at 360px.

## Lighthouse scores (local)

`@lhci/cli` is wired at the repo root (`pnpm perf:lighthouse`). Copy manual run output into `docs/ops/lighthouse-vendor-layout-360/after/` once LHCI is available.

| Route            | Before (founder report) | After (this branch)         |
| ---------------- | ----------------------- | --------------------------- |
| `/en`            | ~70 a11y (shared shell) | _capture with script above_ |
| `/en/orders`     | ~70                     | _capture_                   |
| `/en/listings`   | ~70                     | _capture_                   |
| `/en/events/new` | ~70                     | _capture_                   |
| `/en/jobs`       | ~70                     | _capture_                   |
