# Friction D — admin config flags (glass)

360×780 WebP before/after captures for the grouped flags page (`PR #1307`). Glass uses shared `packages/ui` tokens (`v-glass*`, 14px blur, opaque fallback under `@supports` / `prefers-reduced-transparency` / `prefers-contrast:more`).

| File                          | Theme | Phase                                             |
| ----------------------------- | ----- | ------------------------------------------------- |
| `flags-360-light-before.webp` | light | pre-glass sticky nav + status strip               |
| `flags-360-dark-before.webp`  | dark  | same                                              |
| `flags-360-light-after.webp`  | light | sticky glass config tabs + glass money hint strip |
| `flags-360-dark-after.webp`   | dark  | same                                              |

## Capture

Admin dev with harness env (see `docs/ops/screenshots/harness/README.md`, port 54333), then:

```bash
node docs/ops/screenshots/friction-d/capture-flags.mjs before   # or after
```

Requires `/admin/config/flags` fixture in `fixtures-admin.mjs`. Signed in as superadmin via loopback JWT.
