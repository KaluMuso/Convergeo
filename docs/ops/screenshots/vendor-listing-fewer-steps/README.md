# Vendor quick-list fewer steps (task f)

360×780 WebP, light and dark (`data-theme`), signed in via `docs/ops/screenshots/harness` fixtures.

| File                               | When                                         |
| ---------------------------------- | -------------------------------------------- |
| `quick-list-360-light-before.webp` | `origin/master` before disclosure + upload % |
| `quick-list-360-dark-before.webp`  | same                                         |
| `quick-list-360-light-after.webp`  | Branch with More details + price on top      |
| `quick-list-360-dark-after.webp`   | same                                         |

Regenerate (vendor dev on :3001, mock :54332):

```bash
# before (from a master worktree checkout)
PREFIX=quick-list OUT_DIR=docs/ops/screenshots/vendor-listing-fewer-steps node docs/ops/screenshots/vendor-listing-fewer-steps/capture.mjs

# after (from feature branch; files land as quick-list-360-* — rename or set PREFIX)
PREFIX=quick-list OUT_DIR=docs/ops/screenshots/vendor-listing-fewer-steps node docs/ops/screenshots/vendor-listing-fewer-steps/capture.mjs
```

Photo upload progress (filename + percent) is visible on the listing edit **Photos** section via `UploadDropzone` when a file is uploading.
