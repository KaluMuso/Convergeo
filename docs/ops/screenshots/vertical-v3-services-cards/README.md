# V3 services cards

360px WebP of `(dev)/ui/vertical-services`.

- `*-before` — solid bordered cards and a plain header (the live services grid treatment).
- `*-after` — glass cards (`v-glass--card`) and an ink header (`bg-display-ink` / `text-surface`) on the V1 shell.
- `*-coming-soon` — glass detail with `servicesLive` off. The sticky action is the bookable archetype resolved to Coming soon.

Both demo flags are required. Live Book now also needs storefront `verticalShellV2` and `servicesLive` (the capture turns those on with `shell=1&live=1`).

Regenerate:

```bash
export NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
export NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO=true
# customer dev on :3000
node docs/ops/screenshots/vertical-v3-services-cards/capture.mjs
```
