# Batch F — Lighthouse (360px mobile)

Config: `scripts/ci/lighthouse-batch-f-ui.json`

Routes touched in Batch F:

| App      | Route               | URL (local)                          |
| -------- | ------------------- | ------------------------------------ |
| Customer | Checkout            | `http://localhost:3000/en/checkout`  |
| Admin    | Services oversight  | `http://localhost:3002/en/services`  |
| Admin    | Inventory oversight | `http://localhost:3002/en/inventory` |
| Admin    | Offers board        | `http://localhost:3002/en/offers`    |

## Run

With customer on 3000 and admin on 3002 (signed-in harness or Cloudflare Access bypass as usual):

```bash
pnpm perf:lighthouse -- --config=scripts/ci/lighthouse-batch-f-ui.json --output=docs/ops/lighthouse-batch-f-ui-after.json
```

Save a baseline before changes as `docs/ops/lighthouse-batch-f-ui-before.json` on `master` when comparing regressions.

## This branch (after)

Recorded on cloud agent VM with content-readiness harness (single run, Fast 3G emulation):

| URL            | Performance | Accessibility | Best practices | SEO |
| -------------- | ----------- | ------------- | -------------- | --- |
| `/en/checkout` | TBD         | TBD           | TBD            | TBD |
| Admin routes   | TBD         | TBD           | TBD            | TBD |

Re-run locally after marking PR ready and paste medians here if CI does not collect them.
