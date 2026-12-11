# Issue #1325 — `/verify` screenshots

360px mobile captures for the public vendor verification page (`/en/verify`).

| File                           | State                                        |
| ------------------------------ | -------------------------------------------- |
| `before/verify-360-light.webp` | Empty lookup (no `slug` query)               |
| `before/verify-360-dark.webp`  | Empty lookup, dark theme                     |
| `after/verify-360-light.webp`  | Result for fixture shop `kabulonga-tech-hub` |
| `after/verify-360-dark.webp`   | Same lookup, dark theme                      |

Regenerate:

```bash
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54331 \
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54331/auth/v1 \
NEXT_PUBLIC_SUPABASE_ANON_KEY=screenshot \
pnpm --filter customer dev
```

In another shell:

```bash
node docs/ops/screenshots/verify1325/capture.mjs
```

The capture script starts the loopback mock API on port `54331` (includes `GET /directory/{slug}` for screenshot shops).
