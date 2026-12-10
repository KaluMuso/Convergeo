# Friction E — returns entry + glass status strips

360×780 WebP captures with the loopback fixture backend (`docs/ops/screenshots/harness/mock-backend.mjs`).

```bash
# Terminal 1 — customer dev (repo root)
pnpm dev --filter customer

# Terminal 2
CUSTOMER_URL=http://127.0.0.1:3000 node docs/ops/screenshots/friction-e/capture.mjs after
```

**After** shots (this branch): `account`, empty `cart`, and `orders?from=returns` in light and dark.

**Before** shots: run the same command on merge-base `2642f7e3a` (pre friction E) in a separate worktree, naming output `before`.
