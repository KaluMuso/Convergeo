# Vertical shell v2 — products and directory

360px WebP captures of the dev preview routes. **Before** is the V1 shell (`?chrome=v1`). **After** is the black glass chrome with the vendor brand accent.

Routes stay 404 unless both gates are on (same pattern as the V1 shell preview):

- `NEXT_PUBLIC_ENABLE_UI_PREVIEW=true` (production UI preview layout)
- `NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO=true`

Live `/p/[slug]` and `/v/[slug]` do not use these routes. They add the chrome only when `fetchStorefrontConfig().verticalShellV2` is true (`vertical_shell_v2`, default off).

Regenerate:

```bash
export NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
export NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO=true
# customer dev on :3000 (see AGENTS.md)
node docs/ops/screenshots/vertical-v2-products-directory/capture.mjs
```
