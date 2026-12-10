// 360px WebP captures for vendor ZRA tax fields (before=503, after=data).
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const MODE = process.argv[2] === "before" ? "before" : "after";
const VENDOR = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const ORDER_ID = "0d000000-0000-4000-8000-000000001027";
const MAX_BYTES = 80 * 1024;

process.env.SCREENSHOT_TAX_UNAVAILABLE = MODE === "before" ? "1" : "0";

const ROUTES = [
  { name: "profile", path: "/en/profile", waitFor: "[data-testid=vendor-tpin-section]" },
  {
    name: "order-detail",
    path: `/en/orders/${ORDER_ID}`,
    waitFor: "[data-testid=vendor-smart-invoice-section]",
  },
];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, fullPage: true });
    if (data.length <= MAX_BYTES) return data;
  }
  return page.screenshot({ type: "webp", quality: 28, fullPage: true });
}

async function main() {
  await mkdir(HERE, { recursive: true });
  const mock = await startMockBackend({ port: 54332 });
  mock.setRoles(["customer", "vendor"]);
  const cookie = mock.sessionCookie();

  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  try {
    for (const route of ROUTES) {
      for (const theme of ["light", "dark"]) {
        const context = await browser.createBrowserContext();
        const page = await context.newPage();
        await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
        await page.emulateMediaFeatures([
          { name: "prefers-color-scheme", value: theme },
          { name: "prefers-reduced-motion", value: "reduce" },
        ]);
        await context.setCookie({ ...cookie, url: VENDOR, sameSite: "Lax" });
        await page.goto(`${VENDOR}${route.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
        await page.waitForSelector(route.waitFor, { timeout: 60_000 });
        await new Promise((resolve) => setTimeout(resolve, 800));
        const data = await encodeWithinBudget(page);
        const file = `${route.name}-360-${theme}-${MODE}.webp`;
        await writeFile(join(HERE, file), data);
        console.log(`${file} ${(data.length / 1024).toFixed(1)} KB`);
        await context.close();
      }
    }
  } finally {
    await browser.close();
    await mock.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});