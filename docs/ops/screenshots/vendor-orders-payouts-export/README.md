# Vendor orders + payouts CSV export (Task D)

360×780 WebP captures of `/en/payouts` on the vendor app using the loopback fixture harness (`docs/ops/screenshots/harness`).

| Folder   | Contents                                       |
| -------- | ---------------------------------------------- |
| `before` | Payouts page before the export section landed  |
| `after`  | Payouts page with date range + download button |

Regenerate (vendor `next dev` on :3001 + fixture env from harness README):

```bash
node docs/ops/screenshots/vendor-orders-payouts-export/capture.mjs
```
