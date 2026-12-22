# Lane C-U24 — Book a visit pilot page (360px)

Customer route: `http://127.0.0.1:3000/en/book-a-visit`

Requires the customer dev server and (for the Facebook row link)  
`NEXT_PUBLIC_SOCIAL_FACEBOOK_URL` set to the Convergeo page URL.

```bash
NEXT_PUBLIC_SOCIAL_FACEBOOK_URL=https://www.facebook.com/convergeozm pnpm --filter customer dev
node docs/ops/screenshots/c-u24-book-a-visit/capture.mjs
```

Outputs `book-a-visit-360-light.webp` and `book-a-visit-360-dark.webp` in this folder.
