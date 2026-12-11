# C-U25 — Hide Zamtel on seller payout method

360×780 WebP, light and dark (`data-theme`), signed in via `docs/ops/screenshots/harness`.

| File                                        | Scenario                                                               |
| ------------------------------------------- | ---------------------------------------------------------------------- |
| `payout-method-360-light.webp`              | `payout_zamtel_enabled` off (default); Zamtel absent from network list |
| `payout-method-360-dark.webp`               | Same, dark theme                                                       |
| `payout-method-saved-zamtel-360-light.webp` | Saved Zamtel number, flag off, read-only note                          |
| `payout-method-saved-zamtel-360-dark.webp`  | Same, dark theme                                                       |

Vendor dev on :3001 with harness env (see harness README). Then:

```bash
node docs/ops/screenshots/c-u25-payout-zamtel/capture.mjs
```
