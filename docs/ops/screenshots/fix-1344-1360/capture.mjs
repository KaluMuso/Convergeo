// 360px light/dark evidence for #1344 (login phoneHelp) and #1360 (chip tap targets).
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = HERE;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";

const ROUTES = [
  { name: "login", path: "/en/login" },
  { name: "category-sort", path: "/en/c/electronics" },
  { name: "pdp-tabs", path: "/en/p/hp-250-g9-core-i5" },
];

async function main() {
  await mkdir(OUT, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  try {
    for (const route of ROUTES) {
      for (const theme of ["light", "dark"]) {
        const page = await browser.newPage();
        await page.setViewport({ width: 360, height: 900, isMobile: true, hasTouch: true });
        await page.emulateMediaFeatures([
          { name: "prefers-color-scheme", value: theme },
          { name: "prefers-reduced-motion", value: "reduce" },
        ]);
        await page.goto(`${BASE}${route.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
        await new Promise((r) => setTimeout(r, 1200));
        await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
        const file = join(OUT, `${route.name}-360-${theme}.webp`);
        await page.screenshot({ path: file, type: "webp", quality: 72, fullPage: false });
        console.log("wrote", file);
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});