# Lane C-U6 — vendor order detail copy

360×780 WebP, light and dark (`prefers-color-scheme`), signed in via the screenshot harness.

| File                              | Scene                                                                     |
| --------------------------------- | ------------------------------------------------------------------------- |
| `before-order-handoff-360-*.webp` | Processing delivery — raw i18n key under **Ready for the rider** (master) |
| `before-order-ready-360-*.webp`   | Delivery in `ready` — pickup-style QR guidance (master)                   |
| `after-order-handoff-360-*.webp`  | Same handoff actions with helper text                                     |
| `after-order-ready-360-*.webp`    | Delivery `ready` — rider pickup guidance                                  |

Regenerate with vendor dev on :3001 and fixture env (`docs/ops/screenshots/harness/README.md`).
`before` frames replay the pre-fix UX in the browser (raw action helper key + delivery order showing pickup QR copy); `after` frames load the fixed app.

```bash
PHASE=both node docs/ops/screenshots/c-u6-vendor-order-detail/capture.mjs
```
