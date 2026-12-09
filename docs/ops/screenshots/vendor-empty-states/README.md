# Vendor queue empty states (360px)

Screenshots of vendor list pages in the **empty** and **error-free** path, using the loopback mock backend (`docs/ops/screenshots/harness/`).

| Route          | File prefix |
| -------------- | ----------- |
| `/en/services` | `services`  |
| `/en/returns`  | `returns`   |
| `/en/disputes` | `disputes`  |
| `/en/reviews`  | `reviews`   |
| `/en/jobs`     | `jobs`      |
| `/en/rfq`      | `rfq`       |
| `/en/offers`   | `offers`    |

`before-*` = plain paragraph / inline error chrome on `master` before this pass.  
`after-*` = `VendorEmptyState` / `VendorErrorState` with `vendor.boards.states.*` copy.

Capture (vendor dev on 3001, mock on 54332):

```bash
node docs/ops/screenshots/harness/capture.mjs vendor services-empty returns-empty disputes-empty reviews-empty jobs-empty rfq-empty offers-empty
```
