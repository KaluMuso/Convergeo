// PR #1309 glass surfaces — 360px home, light + dark (before/after folders).
// Usage: OUT_DIR=before|after node docs/ops/screenshots/pr1309-glass/capture.mjs
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, process.env.OUT_DIR ?? "after");
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";

const mock = await startMockBackend({ port: 54331, role: "customer" });
const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

try {
  await mkdir(OUT, { recursive: true });
  for (const theme of ["light", "dark"]) {
    const page = await browser.newPage();
    await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    await page.goto(`${BASE}/en`, { waitUntil: "networkidle2", timeout: 120_000 });
    await page.evaluate((t) => {
      document.documentElement.setAttribute("data-theme", t);
    }, theme);
    await page.waitForNetworkIdle({ idleTime: 400, timeout: 30_000 }).catch(() => {});
    const file = join(OUT, `home-360-${theme}.webp`);
    await page.screenshot({
      path: file,
      type: "webp",
      quality: 72,
      clip: { x: 0, y: 0, width: 360, height: 780 },
    });
    await page.close();
    console.log("wrote", file);
  }
} finally {
  await browser.close();
  await mock.close();
}