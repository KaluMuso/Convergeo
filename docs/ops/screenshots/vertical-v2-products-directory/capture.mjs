/**
 * 360px light + dark, before (v1 shell) and after (v2 chrome) captures.
 * Requires customer dev on :3000 with:
 *   NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
 *   NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO=true
 */
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = __dirname;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";

const SHOTS = [
  {
    name: "vertical-products",
    route: "/en/ui/vertical-products",
    ready: '[data-testid="vertical-products-demo"]',
  },
  {
    name: "vertical-directory",
    route: "/en/ui/vertical-directory",
    ready: '[data-testid="vertical-directory-demo"]',
  },
];

async function capture() {
  await mkdir(OUT_DIR, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2 });
  await page.evaluateOnNewDocument(() => {
    localStorage.removeItem("vg-theme");
  });

  for (const shot of SHOTS) {
    for (const scheme of ["light", "dark"]) {
      for (const phase of ["before", "after"]) {
        await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
        const query = phase === "before" ? "?chrome=v1" : "";
        await page.goto(`${BASE}${shot.route}${query}`, {
          waitUntil: "networkidle0",
          timeout: 120_000,
        });
        await page.waitForSelector(shot.ready, { timeout: 30_000 });
        await page.waitForSelector('[data-testid="vertical-shell"]', { timeout: 30_000 });
        await page.evaluate(() => {
          document.querySelectorAll("nextjs-portal").forEach((node) => node.remove());
        });
        const out = path.join(OUT_DIR, `${shot.name}-360-${scheme}-${phase}.webp`);
        await page.screenshot({ path: out, type: "webp", fullPage: true });
        console.log(`wrote ${out}`);
      }
    }
  }

  await browser.close();
}

capture().catch((error) => {
  console.error(error);
  process.exit(1);
});
