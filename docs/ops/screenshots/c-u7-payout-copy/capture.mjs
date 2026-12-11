// C-U7: vendor payouts header copy + home payoutsPilot task at 360px light/dark.
// From repo root (vendor dev on :3001 with harness env — see README.md):
//   node docs/ops/screenshots/c-u7-payout-copy/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = HERE;
const BASE = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const MOCK_PORT = 54332;
const MAX_BYTES = 80 * 1024;

const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

const NO_PAYOUT_MSISDN = [
  [
    "GET",
    "/vendor/payouts",
    {
      escrow_held_ngwee: 389_900,
      released_available_ngwee: 218_450,
      paid_out_ngwee: 4_862_300,
      payouts_blocked: false,
      payouts_paused: false,
      payout_hold_until: null,
      payout_msisdn: null,
      payout_rail: null,
    },
  ],
  ["GET", "/vendor/payouts/history", { items: [] }],
];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= MAX_BYTES) return { data, quality };
  }
  throw new Error(`screenshot over ${MAX_BYTES} bytes`);
}

async function shot(page, path, file) {
  await page.goto(`${BASE}${path}`, { waitUntil: "networkidle0", timeout: 120_000 });
  await new Promise((resolve) => setTimeout(resolve, 1500));
  await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
  const { data, quality } = await encodeWithinBudget(page);
  await writeFile(join(OUT, file), data);
  console.log(`${file} ${(data.length / 1024).toFixed(1)} KB q${quality}`);
}

async function main() {
  await mkdir(OUT, { recursive: true });
  const backend = await startMockBackend({ port: MOCK_PORT });
  backend.setRoles(["customer", "vendor"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  const homeOnly = process.env.HOME_ONLY === "1";
  let activeBackend = backend;

  try {
    if (homeOnly) {
      await backend.close();
      activeBackend = await startMockBackend({ port: MOCK_PORT, extraFixtures: NO_PAYOUT_MSISDN });
      activeBackend.setRoles(["customer", "vendor"]);
    } else {
      for (const theme of THEMES) {
        const context = await browser.createBrowserContext();
        const page = await context.newPage();
        await page.setViewport(VIEWPORT);
        await page.emulateMediaFeatures([
          { name: "prefers-color-scheme", value: theme },
          { name: "prefers-reduced-motion", value: "reduce" },
        ]);
        const cookie = activeBackend.sessionCookie();
        await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
        await shot(page, "/en/payouts", `payouts-360-${theme}.webp`);
        await context.close();
      }
    }

    if (homeOnly) {
      for (const theme of THEMES) {
        const context = await browser.createBrowserContext();
        const page = await context.newPage();
        await page.setViewport(VIEWPORT);
        await page.emulateMediaFeatures([
          { name: "prefers-color-scheme", value: theme },
          { name: "prefers-reduced-motion", value: "reduce" },
        ]);
        const cookie = activeBackend.sessionCookie();
        await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
        await shot(page, "/en", `home-payouts-pilot-360-${theme}.webp`);
        await context.close();
      }
    }
  } finally {
    await browser.close();
    await activeBackend.close();
  }
}

await main();