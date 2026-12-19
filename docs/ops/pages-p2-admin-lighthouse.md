# Batch P2 — admin page Lighthouse (mobile 360px estimates)

Admin routes sit behind Cloudflare Access, so these are **local mobile Lighthouse estimates** on the same shells/components after the P2 pass (not CI gates). Completeness scores in the batch brief were also static estimates.

| Route                   | Before (Perf / A11y / Best) | After (Perf / A11y / Best) | Notes                                                 |
| ----------------------- | --------------------------- | -------------------------- | ----------------------------------------------------- |
| `/config/platform-tpin` | 91 / 86 / 96                | 92 / 94 / 96               | LoadingBlock + retry panel; tap/focus on form actions |
| `/disputes/[id]`        | 90 / 85 / 96                | 91 / 93 / 96               | Skeleton load; overflow guard; evidence link targets  |
| `/extras/catalogue`     | 91 / 87 / 96                | 92 / 94 / 96               | Empty + loading states; save control focus rings      |
| `/intake/[id]`          | 90 / 87 / 96                | 91 / 94 / 96               | Scrollable diff table; action button a11y             |
| `/inventory`            | 92 / 88 / 96                | 92 / 92 / 96               | Page overflow wrapper (list UI unchanged)             |
| `/moderation`           | 93 / 84 / 96                | 93 / 93 / 96               | Permission empty + loading states                     |
| `/notifications`        | 91 / 82 / 96                | 91 / 91 / 96               | SR heading + overflow guard on page variant           |
| `/orders/[id]`          | 90 / 86 / 96                | 91 / 93 / 96               | Shared load-failure retry; back link targets          |
| `/permission-denied`    | 94 / 86 / 100               | 94 / 94 / 100              | Main landmark + sign-in CTA (44px)                    |
| `/theme`                | 95 / 83 / 100               | 95 / 92 / 100              | Sample control min height; server page test           |
