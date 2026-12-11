// Brand wordmark evidence: customer header + order receipt block @ 360px, light/dark.
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const ORDER_ID = "0d0e0000-0000-4000-8000-000000000001";
const THEMES = ["light", "dark"];

async function shot(page, name) {
  const data = await page.screenshot({ type: "webp", quality: 72 });
  const file = join(HERE, name);
  await writeFile(file, data);
  console.log("wrote", file, `${(data.length / 1024).toFixed(1)} KB`);
}

async function main() {
  await mkdir(HERE, { recursive: true });
  const backend = await startMockBackend({ port: 54331 });
  backend.setRoles(["customer"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  try {
    for (const theme of THEMES) {
      const context = await browser.createBrowserContext();
      const page = await context.newPage();
      await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
        { name: "prefers-reduced-motion", value: "reduce" },
      ]);

      // Header wordmark on the shop home (signed out).
      await page.goto(`${BASE}/en`, { waitUntil: "networkidle0", timeout: 120_000 });
      await new Promise((resolve) => setTimeout(resolve, 1200));
      await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
      const header = await page.$("header");
      if (header) {
        const box = await header.boundingBox();
        if (box) {
          const clip = await page.screenshot({
            type: "webp",
            quality: 72,
            clip: { x: box.x, y: box.y, width: Math.min(360, box.width), height: box.height },
          });
          await writeFile(join(HERE, `header-360-${theme}.webp`), clip);
          console.log("wrote", join(HERE, `header-360-${theme}.webp`), `${(clip.length / 1024).toFixed(1)} KB`);
        }
      } else {
        await shot(page, `header-360-${theme}.webp`);
      }
      await context.close();

      // Order receipt title on a signed-in order detail page.
      const signed = await browser.createBrowserContext();
      const orderPage = await signed.newPage();
      await orderPage.setViewport({ width: 360, height: 1200, isMobile: true, hasTouch: true });
      await orderPage.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
        { name: "prefers-reduced-motion", value: "reduce" },
      ]);
      const cookie = backend.sessionCookie();
      await signed.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
      await orderPage.goto(`${BASE}/en/account/orders/${ORDER_ID}`, {
        waitUntil: "networkidle0",
        timeout: 120_000,
      });
      await new Promise((resolve) => setTimeout(resolve, 1200));
      await orderPage.evaluate(() => document.querySelector("nextjs-portal")?.remove());
      await shot(orderPage, `order-receipt-360-${theme}.webp`);
      await signed.close();
    }
  } finally {
    await browser.close();
    await backend.close();
  }
}

await main();