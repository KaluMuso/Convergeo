// 360×780 WebP captures for friction E (returns entry + trust strips).
//   CUSTOMER_URL=http://127.0.0.1:3000 node docs/ops/screenshots/friction-e/capture.mjs after
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const MAX_BYTES = 120 * 1024;
const tag = process.argv[2] === "before" ? "before" : "after";
const base = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";

const ROUTES = [
  { name: "account", path: "/en/account" },
  { name: "cart-empty", path: "/en/cart", emptyApi: true },
  { name: "orders-returns", path: "/en/account/orders?from=returns" },
];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, fullPage: true });
    if (data.length <= MAX_BYTES) return { data, quality };
  }
  const data = await page.screenshot({ type: "webp", quality: 28, fullPage: true });
  return { data, quality: 28 };
}

async function main() {
  const backend = await startMockBackend({ port: 54341, roles: ["customer"] });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  await mkdir(HERE, { recursive: true });

  try {
    for (const route of ROUTES) {
      for (const theme of ["light", "dark"]) {
        backend.setEmptyApi(route.emptyApi === true);
        const context = await browser.createBrowserContext();
        const page = await context.newPage();
        const cookie = backend.sessionCookie();
        await context.setCookie({ ...cookie, url: base, sameSite: "Lax" });
        await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
        await page.emulateMediaFeatures([
          { name: "prefers-color-scheme", value: theme },
          { name: "prefers-reduced-motion", value: "reduce" },
        ]);
        if (route.emptyApi) {
          await page.setExtraHTTPHeaders({ "cache-control": "no-cache" });
        }
        await page.goto(`${base}${route.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
        await new Promise((resolve) => setTimeout(resolve, 1200));
        await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
        const { data, quality } = await encodeWithinBudget(page);
        const file = `${route.name}-360-${theme}-${tag}.webp`;
        await writeFile(join(HERE, file), data);
        console.log(`${file} ${(data.length / 1024).toFixed(1)} KB q${quality}`);
        await context.close();
      }
    }
  } finally {
    await browser.close();
    await backend.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});