# C-U19 — vendor shell + admin SLA chips (360px)

360×780 WebP, light and dark (`data-theme`), signed in via `docs/ops/screenshots/harness` fixtures.

| File                                           | Shows                                                         |
| ---------------------------------------------- | ------------------------------------------------------------- |
| `vendor-shell-360-light.webp` / `*-dark.webp`  | Business switcher tap targets; theme toggle absent below `lg` |
| `admin-kyc-sla-360-light.webp` / `*-dark.webp` | KYC queue SLA rows using shared `StatusChip`                  |

Capture (vendor on :3001, admin on :3002, mock on :54333):

```bash
node docs/ops/screenshots/c-u19/capture.mjs
```
