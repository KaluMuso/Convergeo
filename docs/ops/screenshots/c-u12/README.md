# C-U12 a11y token pass — status chip screenshots

360×640 viewport, mono accent, warning tone chip (`Needs action` / `Placed`).

|                                | Light                         | Dark                         |
| ------------------------------ | ----------------------------- | ---------------------------- |
| **Before** (`text-warning`)    | `before/before-light-360.png` | `before/before-dark-360.png` |
| **After** (`text-warning-ink`) | `after/after-light-360.png`   | `after/after-dark-360.png`   |

Regenerate:

```bash
cd e2e && npm install && npx playwright install chromium
node docs/ops/screenshots/c-u12/capture.mjs docs/ops/screenshots/c-u12/before before
node docs/ops/screenshots/c-u12/capture.mjs docs/ops/screenshots/c-u12/after after
```
