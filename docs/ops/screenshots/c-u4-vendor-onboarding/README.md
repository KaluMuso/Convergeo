# C-U4 vendor sign-up + ID step (360px)

Captures light/dark WebP at 360×780 for Lane C-U4:

- Email sign-up confirmation dead end (resend + wrong email)
- KYC upload failure with **Try again** after **Use this photo**
- ID status pending (no **Back to home** loop)

Requires vendor dev on port 3001 (or `VENDOR_URL`) and the loopback mock backend from `docs/ops/screenshots/harness/`.

```bash
pnpm dev   # from repo root (starts vendor on :3001)
node docs/ops/screenshots/c-u4-vendor-onboarding/capture.mjs
```
