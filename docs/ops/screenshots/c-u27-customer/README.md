# C-U27 customer — solid black chrome screenshots

360px PNG fixtures for lane **C-U27** (customer shell): header, bottom tab bar, and filter sidebar on opaque black chrome (no `backdrop-filter`).

## Regenerate

```bash
# After — current branch
node docs/ops/screenshots/c-u27-customer/capture.mjs docs/ops/screenshots/c-u27-customer/after after

# Before — checkout parent / pre-C-U27 commit, then:
node docs/ops/screenshots/c-u27-customer/capture.mjs docs/ops/screenshots/c-u27-customer/before before
```

Requires Playwright Chromium from `e2e/` (`pnpm install` at repo root).
