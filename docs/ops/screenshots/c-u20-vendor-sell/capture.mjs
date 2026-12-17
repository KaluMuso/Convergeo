// C-U20: customer /en/sell pitch copy at 360px light/dark.
// From repo root (customer dev on :3000):
//   node docs/ops/screenshots/c-u20-vendor-sell/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = HERE;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const MAX_BYTES = 80 * 1024;

const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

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

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
await mkdir(OUT, { recursive: true });

try {
  for (const theme of THEMES) {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    await page.setViewport(VIEWPORT);
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    await shot(page, "/en/sell", `sell-360-${theme}.webp`);
    await context.close();
  }
} finally {
  await browser.close();
}