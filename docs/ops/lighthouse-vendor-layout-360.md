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

1. Start harness mock + vendor dev (`docs/ops/screenshots/harness/README.md`, port `54332`).
2. From repo root:

```bash
node e2e/scripts/vendor-lighthouse-360.mjs before   # optional baseline on master
# …apply S1 shell changes…
node e2e/scripts/vendor-lighthouse-360.mjs after
```

Artifacts land in `docs/ops/lighthouse-vendor-layout-360/{before|after}/`.

## Playwright overflow check

```bash
P=54339
# terminal A: API fixture
node -e "import('./docs/ops/screenshots/harness/mock-backend.mjs').then(async m=>{const b=await m.startMockBackend({port:$P});b.setRoles(['vendor']);})"
# terminal B: vendor dev (same port)
P=$P NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
  NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
  NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:$P \
  NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME=convergeo pnpm --filter vendor dev
# terminal C: session + tests (mock already running → pass VENDOR_FIXTURE_SESSION)
export VENDOR_FIXTURE_SESSION="$(MOCK_PORT=$P node docs/ops/screenshots/harness/print-vendor-session.mjs)"
cd e2e && E2E_VENDOR_BASE_URL=http://127.0.0.1:3001 npx playwright test specs/vendor-mobile-layout.spec.ts --project=mobile-390
```

Or let the spec start the mock itself (default port `54339`) with vendor dev pointed at that port and **no** second mock process.

Skips cleanly when the vendor dev server is not running.

## Lighthouse scores (local)

`@lhci/cli` is wired at the repo root (`pnpm perf:lighthouse`). Copy `e2e/scripts/vendor-lighthouse-360.mjs` output into `docs/ops/lighthouse-vendor-layout-360/after/` once LHCI is available.

| Route            | Before (founder report) | After (this branch)         |
| ---------------- | ----------------------- | --------------------------- |
| `/en`            | ~70 a11y (shared shell) | _capture with script above_ |
| `/en/orders`     | ~70                     | _capture_                   |
| `/en/listings`   | ~70                     | _capture_                   |
| `/en/events/new` | ~70                     | _capture_                   |
| `/en/jobs`       | ~70                     | _capture_                   |
