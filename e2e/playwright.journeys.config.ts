import { defineConfig, devices } from "@playwright/test";

import { ORIGINS, STUB_ORIGIN, STUB_PORT } from "./journeys/origins";

/**
 * The three main journeys, run against the three apps on this machine with a
 * stand-in for Supabase Auth and the API (journeys/stub.mjs). No staging, no
 * database, no provider. It proves the screens, the sign-in gates and what the
 * apps send; the API's own rules are proven by the API tests.
 */
const executablePath = process.env.PW_CHROMIUM_PATH || undefined;

const appEnv = {
  NEXT_PUBLIC_SUPABASE_URL: STUB_ORIGIN,
  NEXT_PUBLIC_SUPABASE_ANON_KEY: "journey-anon-key",
  NEXT_PUBLIC_API_BASE_URL: STUB_ORIGIN,
  NEXT_PUBLIC_VERGEO_API_URL: STUB_ORIGIN,
  NEXT_PUBLIC_DEPLOYMENT_PLANE: "development",
  NEXT_TELEMETRY_DISABLED: "1",
};

const app = (name: keyof typeof ORIGINS) => ({
  command: `pnpm exec next dev --port ${new URL(ORIGINS[name]).port}`,
  cwd: `../apps/${name}`,
  url: `${ORIGINS[name]}/en/health`,
  env: appEnv,
  timeout: 180_000,
  reuseExistingServer: !process.env.CI,
});

export default defineConfig({
  testDir: "./journeys",
  testMatch: "*.spec.ts",
  globalSetup: "./journeys/warm-up.ts",
  // One stub with one set of test data: one test at a time.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  // A dev server compiles each screen the first time it is opened (see warm-up.ts).
  timeout: 240_000,
  expect: { timeout: 60_000 },
  reporter: [["list"]],
  outputDir: "results/journeys",
  use: {
    ...devices["Pixel 7"],
    viewport: { width: 360, height: 800 },
    serviceWorkers: "block",
    actionTimeout: 60_000,
    navigationTimeout: 180_000,
    trace: "retain-on-failure",
    launchOptions: executablePath ? { executablePath } : {},
  },
  webServer: [
    {
      command: "node journeys/stub.mjs",
      url: `${STUB_ORIGIN}/__test/ready`,
      env: { JOURNEY_STUB_PORT: String(STUB_PORT) },
      reuseExistingServer: !process.env.CI,
    },
    app("customer"),
    app("vendor"),
    app("admin"),
  ],
});
