# C-U7 vendor payout copy (360px)

King-aligned `payouts.feeNote` on `/en/payouts` and the home `payoutsPilot` task card.

## Payouts page (live balances UI)

```bash
P=54332
NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:$P \
NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME=convergeo \
NEXT_PUBLIC_VENDOR_PAYOUTS_ENABLED=true \
pnpm --filter vendor dev
```

```bash
node docs/ops/screenshots/c-u7-payout-copy/capture.mjs
```

Produces `payouts-360-light.webp` and `payouts-360-dark.webp`.

## Home payoutsPilot card (payouts still off)

Stop the dev server and restart **without** `NEXT_PUBLIC_VENDOR_PAYOUTS_ENABLED` (pilot info task instead of “add MoMo”).

```bash
HOME_ONLY=1 node docs/ops/screenshots/c-u7-payout-copy/capture.mjs
```

Produces `home-payouts-pilot-360-light.webp` and `home-payouts-pilot-360-dark.webp`.
