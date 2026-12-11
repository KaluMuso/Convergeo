# Issue #1281 — Terms intro legal entity (#1283)

Terms **Introduction** section only (`#introduction`), viewport **360×780**, light and dark (`prefers-color-scheme`).

| Variant                                           | Files                                      |
| ------------------------------------------------- | ------------------------------------------ |
| Before (no legal-entity line in intro)            | `terms-intro-before-360-{light,dark}.webp` |
| After (`Convergeo Online Services` once in intro) | `terms-intro-after-360-{light,dark}.webp`  |

Regenerate (customer `next dev` on :3000):

```bash
PREFIX=before node docs/ops/screenshots/issue-1281/capture-terms-intro.mjs
# apply copy change in packages/i18n/messages/en/legal.json
PREFIX=after node docs/ops/screenshots/issue-1281/capture-terms-intro.mjs
```
