#!/usr/bin/env node
// Blocking admin i18n gate: every key used in apps/admin must resolve in EN/FR/ZH.
// Invoked from perf.yml (with i18n-lint); excluded from turbo vitest so it does not run twice in CI.
// After adding EN admin keys, run with --sync-locales to backfill fr/zh admin.json or the parity test fails.
//
//   node scripts/ci/admin-i18n-keys.mjs
//   node scripts/ci/admin-i18n-keys.mjs --sync-locales
//   pnpm admin:i18n-keys -- --sync-locales

import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

const vitest = spawnSync(
  "pnpm",
  ["--filter", "admin", "exec", "vitest", "run", "lib/admin-i18n-key-audit.test.ts"],
  {
    cwd: ROOT,
    stdio: "inherit",
    env: { ...process.env, VITEST_ADMIN_I18N_GATE: "1" },
  },
);

if (vitest.status !== 0) {
  process.exit(vitest.status ?? 1);
}

if (!process.argv.includes("--sync-locales")) {
  console.log("✔ admin i18n keys — EN/FR/ZH parity for used keys");
  process.exit(0);
}

const sync = spawnSync(
  "node",
  [join(ROOT, "scripts/ci/admin-i18n-sync-locales.mjs")],
  { cwd: ROOT, stdio: "inherit" },
);
process.exit(sync.status ?? 0);