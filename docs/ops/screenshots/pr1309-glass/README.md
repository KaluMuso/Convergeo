# PR #1309 — glass surfaces (360px)

Before/after storefront home at **360×780** in **light** and **dark** (`data-theme`).

Capture (customer dev server + mock API on `54331`):

```bash
OUT_DIR=before node docs/ops/screenshots/pr1309-glass/capture.mjs
# apply glass changes
OUT_DIR=after node docs/ops/screenshots/pr1309-glass/capture.mjs
```

Files: `before/home-360-{light,dark}.webp`, `after/home-360-{light,dark}.webp`.
