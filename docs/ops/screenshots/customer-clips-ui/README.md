# Customer clips UI (M17 slice 4/4)

Capture at **360px** width in **light and dark** after `clips_customer` and `clips` are on in staging.

| Screen               | Route                     | Files                                                         |
| -------------------- | ------------------------- | ------------------------------------------------------------- |
| Real-life feed       | `/en/customer-clips`      | `feed-light-360.webp`, `feed-dark-360.webp`                   |
| My clips             | `/en/account/clips`       | `mine-light-360.webp`, `mine-dark-360.webp`                   |
| Share flow (consent) | `/en/account/clips/share` | `share-consent-light-360.webp`, `share-consent-dark-360.webp` |
| Report dialog        | open Report on feed card  | `report-light-360.webp`, `report-dark-360.webp`               |

With flags **off**, these routes must **404** (no account nav entry).
