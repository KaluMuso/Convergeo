# Vendor ZRA TPIN + Smart Invoice UI

Loopback fixtures (`docs/ops/screenshots/harness`), vendor dev on port 3001, signed in as the screenshot vendor.

| Shot         | Meaning                                                             |
| ------------ | ------------------------------------------------------------------- |
| `*-before-*` | Tax endpoints return 503 — unavailable banner, fields still visible |
| `*-after-*`  | Tax endpoints return data — TPIN / Smart Invoice populated          |

Capture:

```bash
# terminals: mock backend + pnpm --filter vendor dev with API URL pointing at mock
SCREENSHOT_TAX_UNAVAILABLE=1 node docs/ops/screenshots/vendor-zra-tpin/capture.mjs before
node docs/ops/screenshots/vendor-zra-tpin/capture.mjs after
```

Viewport: 360×780 only; themes light and dark.
