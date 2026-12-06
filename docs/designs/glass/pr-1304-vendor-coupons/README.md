# PR #1304 — vendor coupons glass (360px)

Shared glass tokens from `packages/ui` (`--glass-bg-*`, `--glass-border`, `--glass-blur` 14px, `--glass-shadow`) on vendor chrome for the coupons flow.

| Surface                                  | Treatment                                 |
| ---------------------------------------- | ----------------------------------------- |
| Sticky header                            | `glassClass("bar")`                       |
| Trial / status strip                     | `glassClass("bar")`                       |
| Mobile bottom nav                        | `glassClass("bar-bottom")`                |
| More menu drawer                         | `glassClass("overlay")` + `v-glass-scrim` |
| Create coupon form + listing picker rows | solid `bg-surface` (no glass)             |

Fallbacks: `@supports (backdrop-filter)` for blur; `prefers-reduced-transparency`, `prefers-contrast: more`, and `prefers-reduced-motion` force opaque `--surface-elevated`. Text stays on `text` / `text-2` tokens (AA on opaque fallback — see `packages/ui/src/glass.test.ts`).

## Screenshots (360px)

|                                                      | Light                                 | Dark                                |
| ---------------------------------------------------- | ------------------------------------- | ----------------------------------- |
| **Before** (opaque trial strip, `bg-black/40` scrim) | ![before light](before-light-360.png) | ![before dark](before-dark-360.png) |
| **After** (glass tokens)                             | ![after light](after-light-360.png)   | ![after-dark](after-dark-360.png)   |

Regenerate from `fixture.html` with Playwright:

```bash
node e2e/scripts/pr-1304-glass-screenshots.mjs
```
