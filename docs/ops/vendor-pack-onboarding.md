# Admin-assisted vendor pack (concierge onboarding)

`POST /admin/vendors/{vendor_id}/listing-pack` (admin/superadmin, `vendors.manage`).

- Body: `{"rows": [ {<listing CSV columns as strings>, "photo_public_ids": "folder/a;folder/b"} ]}`. Columns are the vendor listing CSV (`docs`: `GET /listings/import/template`).
- **Dry run by default.** `?apply=true` creates listings. Re-running with the same SKUs updates, it does not duplicate.
- **Always drafts.** `status` in the file is overridden to `draft`. The vendor reviews the preview and publishes from their own app. Nothing is live without the vendor's OK.
- Suspended/banned/rejected/closed vendors (the 3 demo shops) are refused with 409 and never touched. `vendor_id` inside the file is ignored.
- Photos: real photos already uploaded to Cloudinary, passed as public ids (max 8, first = main). Never AI images. Prices come only from the file.
- A row with a bad photo id is rejected whole (no half-loaded listing).

Staging first, then prod. Missing catalog products go in through the admin catalog CSV before the pack (`product_id` column).
