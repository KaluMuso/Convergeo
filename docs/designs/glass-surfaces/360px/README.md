# Glass surfaces — 360px evidence

Home viewport (`/en`) at **360×800**, 2× device scale. **Before** = ad-hoc `backdrop-blur` / opaque strips on header and trust strip; **after** = shared `glassClass()` tokens (`--glass-blur` 8–16px via clamp, `--glass-border`, `--glass-shadow`, `--glass-bg-*`) with `@supports (backdrop-filter)` and `prefers-reduced-transparency` / `prefers-contrast: more` fallbacks in `packages/ui/src/styles/base.css`.

Forms and PDP price blocks (`buy-box`, sticky ATC) stay solid `bg-surface`.

| Theme | Before                      | After                      |
| ----- | --------------------------- | -------------------------- |
| Light | `before/home-light-360.png` | `after/home-light-360.png` |
| Dark  | `before/home-dark-360.png`  | `after/home-dark-360.png`  |

Re-capture locally (customer dev on port 3000):

```bash
node scripts/capture-glass-screenshots.mjs docs/designs/glass-surfaces/360px/before
# apply changes, then:
node scripts/capture-glass-screenshots.mjs docs/designs/glass-surfaces/360px/after
```
