# PDP sticky bar — solid price panel

360×780 clips of the mobile sticky add-to-cart bar (`data-testid="pdp-sticky-mobile-atc"`) on the fixture-backed PDP `/en/p/hp-250-g9-core-i5`.

| File                               | Meaning                               |
| ---------------------------------- | ------------------------------------- |
| `before/sticky-bar-360-light.webp` | Solid `bg-surface` bar (pre-fix)      |
| `before/sticky-bar-360-dark.webp`  | Same, dark theme                      |
| `after/sticky-bar-360-light.webp`  | Glass bar + solid price summary panel |
| `after/sticky-bar-360-dark.webp`   | Same, dark theme                      |

Regenerate (customer dev on port 3000 with screenshot fixture env — see `docs/ops/screenshots/harness/README.md`):

```bash
SKIP_MOCK=1 node docs/ops/screenshots/pdp-sticky-bar/capture.mjs before
SKIP_MOCK=1 node docs/ops/screenshots/pdp-sticky-bar/capture.mjs after
```
