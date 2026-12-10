# QA-1 #1188 — vendor KYC step heading

Plain-language heading on the vendor onboarding ID step: **Check your ID** (no “T1 verification” jargon). Fixes [issue #1188](https://github.com/KaluMuso/Convergeo/issues/1188).

Captured at **360×780**, light and dark, against local `vendor` dev + loopback onboarding fixtures (`docs/ops/screenshots/qa-1188/capture.mjs`). The **before** shots substitute the previous heading text in the DOM so the layout matches staging; **after** shots use the live `en` message.

| File                             | Content                 |
| -------------------------------- | ----------------------- |
| `before-kyc-step-360-light.webp` | Old heading copy, light |
| `before-kyc-step-360-dark.webp`  | Old heading copy, dark  |
| `after-kyc-step-360-light.webp`  | Current copy, light     |
| `after-kyc-step-360-dark.webp`   | Current copy, dark      |

```bash
P=54332
NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:$P \
NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME=convergeo \
NEXT_PUBLIC_SHOW_SAMPLE_LISTINGS=0 NEXT_PUBLIC_VENDOR_PAYOUTS_ENABLED=true \
pnpm --filter vendor dev
# separate terminal:
node docs/ops/screenshots/qa-1188/capture.mjs
```
