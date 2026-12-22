# PDP published reviews (#1558 / PR #1561)

360px light/dark screenshots of the PDP Reviews tab using the loopback fixture backend (aggregate count without matching `items` in the mock).

```bash
# Terminal 1 — customer dev against fixture port 54331 (see harness/README.md)
P=54331
NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:$P NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:$P \
NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME=convergeo \
NEXT_PUBLIC_SHOW_SAMPLE_LISTINGS=0 \
pnpm --filter customer dev

# Terminal 2 — capture (mock backend starts inside the script)
node docs/ops/screenshots/pdp-published-reviews-1558/capture.mjs before   # checkout master first
node docs/ops/screenshots/pdp-published-reviews-1558/capture.mjs after    # on the fix branch
```
