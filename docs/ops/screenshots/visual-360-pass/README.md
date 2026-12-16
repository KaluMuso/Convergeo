# 360px visual pass — checkout, PDP, vendor home

Harness captures at **360×780** and **1280×800**, light and dark (`prefers-reduced-motion: reduce`).

## Before / after

| Route                                 | Path                      |
| ------------------------------------- | ------------------------- |
| Checkout (signed in, fulfilment step) | `/en/checkout`            |
| Product PDP                           | `/en/p/hp-250-g9-core-i5` |
| Vendor dashboard                      | `/en` (vendor portal)     |

Screenshots live in `before/` (master baseline) and `after/` (this branch).

## Run

With customer and vendor dev servers pointed at the harness ports (see `docs/ops/screenshots/harness/README.md`):

```bash
mkdir -p docs/ops/screenshots/visual-360-pass/after
SCREENSHOT_TASK=visual-360-pass/after node docs/ops/screenshots/harness/capture.mjs customer pdp checkout
SCREENSHOT_TASK=visual-360-pass/after VENDOR_URL=http://127.0.0.1:3001 node docs/ops/screenshots/harness/capture.mjs vendor home
node docs/ops/screenshots/visual-360-pass/overflow-audit.mjs
```
