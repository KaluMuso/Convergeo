# Customer WCAG AA pass — home, search, PDP, cart

Loopback captures at **360×900** in **light** and **dark** against `pnpm --filter customer dev` with the screenshot harness (`docs/ops/screenshots/harness/mock-backend.mjs` on port **54331**).

## Routes

| Route  | Path                      | Signed in |
| ------ | ------------------------- | --------- |
| Home   | `/en`                     | no        |
| Search | `/en/search?q=laptop`     | no        |
| PDP    | `/en/p/hp-250-g9-core-i5` | no        |
| Cart   | `/en/cart`                | yes       |

## Capture

```bash
node docs/ops/screenshots/customer-a11y-pass/capture.mjs before   # or after
```

## Local axe (critical/serious, WCAG 2 A/AA tags)

```bash
cd e2e && node scripts/customer-a11y-axe.mjs
AXE_THEME=dark node scripts/customer-a11y-axe.mjs
```
