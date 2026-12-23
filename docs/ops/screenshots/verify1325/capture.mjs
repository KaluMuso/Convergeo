// Issue #1325 — /en/verify at 360px, light + dark (before empty / after lookup).
// Usage (customer dev on :3000, mock API via env):
//   NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54331 \
//   NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54331/auth/v1 \
//   NEXT_PUBLIC_SUPABASE_ANON_KEY=screenshot \
//   pnpm --filter customer dev
// Then: node docs/ops/screenshots/verify1325/capture.mjs
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const DEMO_SLUG = "kabulonga-tech-hub";

const mock = await startMockBackend({ port: 54331, role: "customer" });
const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

async function shot(page, file) {
  await page.screenshot({
    path: file,
    type: "webp",
    quality: 72,
    clip: { x: 0, y: 0, width: 360, height: 780 },
  });
  console.log("wrote", file);
}

try {
  for (const [folder, path] of [
    ["before", "/en/verify"],
    ["after", `/en/verify?slug=${encodeURIComponent(DEMO_SLUG)}`],
  ]) {
    const out = join(HERE, folder);
    await mkdir(out, { recursive: true });
    for (const theme of ["light", "dark"]) {
      const page = await browser.newPage();
      await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
      await page.goto(`${BASE}${path}`, { waitUntil: "networkidle2", timeout: 120_000 });
      await page.evaluate((t) => {
        document.documentElement.setAttribute("data-theme", t);
      }, theme);
      await page.waitForSelector("#marketing-main", { timeout: 30_000 });
      if (folder === "after") {
        await page.waitForSelector('[data-testid="vendor-verify-result"]', { timeout: 30_000 });
      }
      await page.waitForNetworkIdle({ idleTime: 400, timeout: 30_000 }).catch(() => {});
      await shot(page, join(out, `verify-360-${theme}.webp`));
      await page.close();
    }
  }
} finally {
  await browser.close();
  await mock.close();
}