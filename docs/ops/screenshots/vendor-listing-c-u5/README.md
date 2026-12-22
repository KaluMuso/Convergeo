# Vendor listing form C-U5 (Lane C-U5)

360×780 WebP, light and dark (`data-theme`), signed in via `docs/ops/screenshots/harness`.

| File                                    | When                                                                   |
| --------------------------------------- | ---------------------------------------------------------------------- |
| `listing-fulfilment-360-*-before.webp`  | `master` — nationwide pickup + both delivery options ticked by default |
| `listing-fulfilment-360-*-after.webp`   | Lusaka delivery + shop pickup only; default delivery                   |
| `listing-edit-delete-360-*-before.webp` | Delete listing runs immediately (no confirm)                           |
| `listing-edit-delete-360-*-after.webp`  | "Are you sure?" confirm modal                                          |

```bash
# vendor dev on :3001 (see harness README), then:
VARIANT=before node docs/ops/screenshots/vendor-listing-c-u5/capture.mjs
VARIANT=after node docs/ops/screenshots/vendor-listing-c-u5/capture.mjs
TARGET=edit-delete VARIANT=before node docs/ops/screenshots/vendor-listing-c-u5/capture.mjs
TARGET=edit-delete VARIANT=after node docs/ops/screenshots/vendor-listing-c-u5/capture.mjs
```
