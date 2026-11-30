import { defineConfig } from "vitest/config";

export default defineConfig({
  esbuild: {
    jsx: "automatic",
  },
  test: {
    // Full-tree admin i18n gate runs only via `node scripts/ci/admin-i18n-keys.mjs`
    // (perf.yml next to i18n-lint), not in the default turbo `pnpm test` shard.
    exclude: [
      "**/node_modules/**",
      ...(process.env.VITEST_ADMIN_I18N_GATE ? [] : ["**/lib/admin-i18n-key-audit.test.ts"]),
    ],
  },
});
