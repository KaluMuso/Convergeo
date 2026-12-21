// 360×780 light/dark captures of /en/config/flags for friction D (before/after glass).
// Prereq: admin `next dev` on :3002 with harness env (NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54333 …).
// Usage: node docs/ops/screenshots/friction-d/capture-flags.mjs <before|after>
import { writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const PHASE = process.argv[2] ?? "after";
if (PHASE !== "before" && PHASE !== "after") {
  console.error("Usage: capture-flags.mjs <before|after>");
  process.exit(1);
}

const BASE = process.env.ADMIN_URL ?? "http://127.0.0.1:3002";
const ROUTE = "/en/config/flags";

async function encodeWebp(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 80 * 1024) return data;
  }
  throw new Error("screenshot over budget");
}

const backend = await startMockBackend({ port: 54333 });
backend.setRoles(["customer", "superadmin"]);
const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-setuid-sandbox"],
});

try {
  for (const theme of ["light", "dark"]) {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    const cookie = backend.sessionCookie();
    await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
    await page.goto(`${BASE}${ROUTE}`, { waitUntil: "networkidle0", timeout: 120_000 });
    await page.waitForSelector('[data-testid="flag-switch-coupons"]', { timeout: 60_000 });
    await new Promise((resolve) => setTimeout(resolve, 800));
    const data = await encodeWebp(page);
    const file = join(HERE, `flags-360-${theme}-${PHASE}.webp`);
    await writeFile(file, data);
    console.log(`wrote ${file} (${(data.length / 1024).toFixed(1)} KB)`);
    await context.close();
  }
} finally {
  await browser.close();
  await backend.close();
}