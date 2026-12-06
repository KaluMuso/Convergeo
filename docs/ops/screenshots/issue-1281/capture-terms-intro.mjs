// Issue #1281 — Terms intro legal-entity wording (360 × light/dark).
// Usage: PREFIX=before node .../capture-terms-intro.mjs
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const PREFIX = process.env.PREFIX ?? "after";
const PATH = "/en/legal/terms#introduction";

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

try {
  await mkdir(HERE, { recursive: true });
  for (const theme of ["light", "dark"]) {
    const page = await browser.newPage();
    await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    await page.goto(`${BASE}${PATH}`, { waitUntil: "networkidle2", timeout: 120_000 });
    await page.waitForSelector("#introduction", { timeout: 60_000 });
    await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
    const section = await page.$("#introduction");
    if (!section) throw new Error("missing #introduction");
    const file = join(HERE, `terms-intro-${PREFIX}-360-${theme}.webp`);
    await section.screenshot({ path: file, type: "webp", quality: 72 });
    await page.close();
    console.log("wrote", file);
  }
} finally {
  await browser.close();
}