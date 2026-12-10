# Brand wordmark — Convergeo customer evidence

360px WebP captures after the Vergeo5 → Convergeo copy pass (customer-facing strings only).

| File                                                           | What it shows                                             |
| -------------------------------------------------------------- | --------------------------------------------------------- |
| `header-360-light.webp` / `header-360-dark.webp`               | Shop header wordmark on `/en`                             |
| `order-receipt-360-light.webp` / `order-receipt-360-dark.webp` | Signed-in order detail — escrow strip “Held by Convergeo” |

Regenerate (customer dev on `:3000`, fixture API on `:54331`):

```bash
NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54331 \
NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54331 \
NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:54331 \
pnpm --filter customer dev

node docs/ops/screenshots/brand-convergeo-wordmark/capture.mjs
```
