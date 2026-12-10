# Vendor sign-in validation timing

360px viewport captures for vendor `/en/login` and `/en/signup` in light and dark.

| File pattern           | Meaning                                              |
| ---------------------- | ---------------------------------------------------- |
| `before-*-360.png`     | `master` chrome before deferred field validation     |
| `after-*-360.png`      | Glass header + solid form panel; required copy gated |
| `after-dark-*-360.png` | Same as after, dark theme                            |

Capture (vendor dev on port 3001):

```bash
# From e2e/ (needs `npm i` + `npx playwright install chromium` once)
# Before — master worktree on another port
SCREENSHOT_LABEL=before VENDOR_URL=http://127.0.0.1:3003 node scripts/capture-vendor-auth-screens.mjs

# After — this branch on :3001
SCREENSHOT_LABEL=after VENDOR_URL=http://127.0.0.1:3001 node scripts/capture-vendor-auth-screens.mjs
```
