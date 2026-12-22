# Issues #1344 + #1360 — auth phoneHelp and 44px chips

360px mobile screenshots (light + dark) after:

- **#1344:** `phoneHelp` no longer repeats the email CTA (inline control on login/signup).
- **#1360:** PLP sort chips, PDP section nav, and storefront category chips use `min-h-11` (44px).

## Routes

| File                                  | Page                                    |
| ------------------------------------- | --------------------------------------- |
| `login-360-{light,dark}.webp`         | `/en/login`                             |
| `category-sort-360-{light,dark}.webp` | `/en/c/electronics` (sort chip row)     |
| `pdp-tabs-360-{light,dark}.webp`      | `/en/p/hp-250-g9-core-i5` (section nav) |

## Capture

With `pnpm dev` (customer on :3000) and optional API mock:

```bash
node docs/ops/screenshots/fix-1344-1360/capture.mjs
```

Set `CUSTOMER_URL` if the app is not on `http://127.0.0.1:3000`.
