# Admin-assisted vendor pack (concierge onboarding)

Two admin endpoints (permission `vendors.manage`: admin/superadmin, and rbac roles carrying that permission; moderators and anonymous are refused):

- `POST /admin/vendors/{vendor_id}/listing-pack/preview` — dry run, writes nothing, not audited.
- `POST /admin/vendors/{vendor_id}/listing-pack` — creates/updates DRAFT listings and attaches photos. Writes one `audit_log` row (`vendor_listing_pack.apply`) with the vendor, counts and SKUs.

Body (every value is sent as a string, e.g. `"price_ngwee":"2500"`; JSON numbers are also accepted, booleans/null are rejected): `{"rows": [ {<listing CSV columns as strings>, "photo_public_ids": "folder/a;folder/b"} ]}`, max 500 rows, cells max 2000 chars. Columns are those of `GET /listings/import/template`.

## Rules (all tested)

- **Always drafts.** `status` in the file is overridden to `draft`; the vendor reviews and publishes from their own app.
- **Vendor allowlist:** only `active` and `pending_kyc` vendors (concierge onboarding happens before KYC finishes). Suspended demo shops, draft and compliance-suspended vendors get 409; unknown vendor 404.
- **Never touches a live listing.** An SKU that already exists as `active`/`paused` is rejected (preview and apply). Existing `draft` SKUs are updated in place and stay draft.
- `vendor_id` in the file is ignored; the vendor comes from the URL.
- **Photos:** real photos already uploaded to Cloudinary, passed as public ids (max 8, first = main). Ids must carry the configured `CLOUDINARY_FOLDER_PREFIX` folder (staging/…), demo media (`demo/…`) is refused. Never AI images. Prices come only from the file.
- A row with any blocking error is not imported at all (no half-loaded listing).
- **Commit semantics:** the listing import is one batch, photos then commit per row. A photo failure is reported on that row (listing saved, re-run to retry); the audit row is still written. Re-running a pack is idempotent.

Staging first, then prod. Missing catalog products go in through the admin catalog CSV before the pack (`product_id` column).

## Founding-vendor offer (0% commission for 60 days)

The first 20 vendors pay 0% commission for 60 days, then the standard category rates. There is no admin screen for it before the pilot; grant it per vendor through the admin API when that vendor's first listing is ready.

1. Confirm the vendor is one of the first 20 (count the grants in the tracker).
2. `POST /admin/config/vendor-commission-overrides` with `{"vendor_id": "<uuid>", "rate_bps": 0, "duration_days": 60, "reason": "Founding vendor offer, <vendor name>"}`. Give `duration_days` only (no `starts_at`/`ends_at`): the 60 days start by themselves on the date of the vendor's first live listing.
3. Log the grant in the onboarding tracker (vendor, date, grant id). The call is audit-logged by the API as well.
4. To undo a grant, use `POST /admin/config/vendor-commission-overrides/{override_id}/revoke`.
5. Check with `GET /admin/config/vendor-commission-overrides` that the grant shows and is not revoked.

The offer only takes effect once the commission-override migration is on prod.
