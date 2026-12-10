#!/usr/bin/env node
/** 360×740 checkout entry screenshots for issue #1371 (no sign-in). */
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import puppeteer from "puppeteer";

const baseUrl = process.env.SCREENSHOT_BASE_URL ?? "http://localhost:3000";
const outDir =
  process.env.SCREENSHOT_OUT_DIR ??
  join(process.cwd(), "docs/ops/screenshots/issue-1371-checkout-load");

mkdirSync(outDir, { recursive: true });

const views = [
  { theme: "light", file: "checkout-360-light.webp" },
  { theme: "dark", file: "checkout-360-dark.webp" },
];

const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 740, deviceScaleFactor: 2 });

  for (const { theme, file } of views) {
    await page.goto(`${baseUrl}/en/checkout`, { waitUntil: "networkidle0", timeout: 120_000 });
    await page.evaluate((t) => {
      document.documentElement.setAttribute("data-theme", t);
    }, theme);
    await page.waitForSelector('[data-testid="checkout-entry-skeleton"], h1', {
      timeout: 30_000,
    });
    await page.screenshot({
      path: join(outDir, file),
      type: "webp",
      fullPage: true,
    });
    console.log(`wrote ${join(outDir, file)}`);
  }
} finally {
  await browser.close();
}