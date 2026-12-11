/**
 * Capture 360px light + dark screenshots of the events poster demo route.
 * Requires customer dev on :3000 with:
 *   NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
 *   NEXT_PUBLIC_ENABLE_VERTICAL_EVENTS_DEMO=true
 */
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = __dirname;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const ROUTE = "/en/ui/vertical-events";

async function capture() {
  await mkdir(OUT_DIR, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2 });
  await page.evaluateOnNewDocument(() => {
    localStorage.removeItem("vg-theme");
  });

  for (const scheme of ["light", "dark"]) {
    await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
    await page.goto(`${BASE}${ROUTE}`, { waitUntil: "networkidle0", timeout: 120_000 });
    await page.waitForSelector('[data-testid="vertical-event-poster"]', { timeout: 30_000 });
    await page.waitForSelector('[data-testid="vertical-sticky-action-bar"]', { timeout: 30_000 });
    await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
    const out = path.join(OUT_DIR, `events-poster-360-${scheme}.webp`);
    await page.screenshot({ path: out, type: "webp", fullPage: true });
    console.log(`wrote ${out}`);
  }

  await browser.close();
}

capture().catch((error) => {
  console.error(error);
  process.exit(1);
});
