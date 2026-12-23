# Vendor listing pack (admin)

360px light/dark captures for `/en/vendor-listing-pack` once the API from PR #1419 is on staging:

1. Start the harness mock backend and admin dev server (see `docs/ops/screenshots/harness/README.md`).
2. Mock `POST /admin/vendors/*/listing-pack/preview` and vendor search responses.
3. Save WebP frames as `vendor-listing-pack-360-light.webp` and `vendor-listing-pack-360-dark.webp`.

This folder is reserved for those artifacts; CI does not gate on them.
