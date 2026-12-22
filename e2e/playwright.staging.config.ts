import { defineConfig, devices } from "@playwright/test";

import { BASE_URL } from "./fixtures/env";

const executablePath = process.env.PW_CHROMIUM_PATH || undefined;
const privateCredentialRun = process.env.E2E_PRIVATE_CREDENTIAL_RUN === "1";

/**
 * Staging-only long-form QA (Batch Q6). Excluded from the default matrix via
 * grepInvert in playwright.config.ts and absence from spec-classification.ts.
 */
export default defineConfig({
  testDir: "./specs",
  testMatch: "**/staging-batch-q6.spec.ts",
  grep: /@staging/,
  timeout: 600_000,
  expect: { timeout: 20_000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  preserveOutput: privateCredentialRun ? "never" : "always",
  use: {
    baseURL: BASE_URL,
    ...devices["Pixel 7"],
    viewport: { width: 390, height: 844 },
    serviceWorkers: "block",
    trace: privateCredentialRun ? "off" : "on-first-retry",
    video: privateCredentialRun ? "off" : "retain-on-failure",
    screenshot: privateCredentialRun ? "off" : "only-on-failure",
    launchOptions: executablePath ? { executablePath } : {},
  },
  projects: [
    {
      name: "staging-qa",
      testMatch: "**/staging-batch-q6.spec.ts",
    },
  ],
});
