// PDP reviews mismatch fix (#1558 / #1561): 360px before/after screenshots.
//   node docs/ops/screenshots/pdp-published-reviews-1558/capture.mjs before|after
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const PHASE = process.argv[2] === "after" ? "after" : "before";
const OUT = join(HERE, PHASE);
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const PDP = "/en/p/hp-250-g9-core-i5";

async function main() {
  await mkdir(OUT, { recursive: true });
  const mock = await startMockBackend({ port: 54331 });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  try {
    for (const theme of ["light", "dark"]) {
      const page = await browser.newPage();
      await page.setViewport({ width: 360, height: 900, isMobile: true, hasTouch: true });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
        { name: "prefers-reduced-motion", value: "reduce" },
      ]);
      await page.goto(`${BASE}${PDP}`, { waitUntil: "networkidle0", timeout: 120_000 });
      await new Promise((r) => setTimeout(r, 1200));
      const reviewsTab = await page.$('[data-testid="pdp-tab-reviews"]');
      if (reviewsTab) {
        await reviewsTab.click();
        await new Promise((r) => setTimeout(r, 600));
      }
      await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
      const file = join(OUT, `pdp-reviews-360-${theme}.webp`);
      await page.screenshot({ path: file, type: "webp", quality: 72, fullPage: true });
      console.log("wrote", file);
      await page.close();
    }
  } finally {
    await browser.close();
    await mock.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});