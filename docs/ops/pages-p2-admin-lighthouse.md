# Batch P2 — admin page Lighthouse (not measured)

Admin routes sit behind Cloudflare Access, so Lighthouse was **not measured** for this PR. No before/after scores exist; the earlier numbers were estimates and have been removed. The Notes column lists what changed per route.

| Route                   | Before (Perf / A11y / Best) | After (Perf / A11y / Best) | Notes                                                 |
| ----------------------- | --------------------------- | -------------------------- | ----------------------------------------------------- |
| `/config/platform-tpin` | not measured                | not measured               | LoadingBlock + retry panel; tap/focus on form actions |
| `/disputes/[id]`        | not measured                | not measured               | Skeleton load; overflow guard; evidence link targets  |
| `/extras/catalogue`     | not measured                | not measured               | Empty + loading states; save control focus rings      |
| `/intake/[id]`          | not measured                | not measured               | Scrollable diff table; action button a11y             |
| `/inventory`            | not measured                | not measured               | Page overflow wrapper (list UI unchanged)             |
| `/moderation`           | not measured                | not measured               | Permission empty + loading states                     |
| `/notifications`        | not measured                | not measured               | SR heading + overflow guard on page variant           |
| `/orders/[id]`          | not measured                | not measured               | Shared load-failure retry; back link targets          |
| `/permission-denied`    | not measured                | not measured               | Main landmark + sign-in CTA (44px)                    |
| `/theme`                | not measured                | not measured               | Sample control min height; server page test           |
