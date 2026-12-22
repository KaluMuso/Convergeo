// Order detail timeline @ 360px light/dark (signed-in fixture order with step timestamps).
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = process.env.OUT_DIR ? join(process.env.OUT_DIR, process.env.PREFIX ?? "after") : HERE;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
/** Shipped prepaid order — fixture timeline stamps use `created_at`. */
const ORDER_ID = "0d0e0000-0000-4000-8000-000000000002";
const THEMES = ["light", "dark"];

async function shot(page, name) {
  const data = await page.screenshot({ type: "webp", quality: 72 });
  const file = join(OUT, name);
  await writeFile(file, data);
  console.log("wrote", file, `${(data.length / 1024).toFixed(1)} KB`);
}

async function main() {
  await mkdir(OUT, { recursive: true });
  const backend = await startMockBackend({ port: Number(process.env.MOCK_PORT ?? 54331) });
  backend.setRoles(["customer"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

  try {
    for (const theme of THEMES) {
      const context = await browser.createBrowserContext();
      const page = await context.newPage();
      await page.setViewport({ width: 360, height: 1200, isMobile: true, hasTouch: true });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
        { name: "prefers-reduced-motion", value: "reduce" },
      ]);
      const cookie = backend.sessionCookie();
      await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
      await page.goto(`${BASE}/en/account/orders/${ORDER_ID}`, {
        waitUntil: "networkidle0",
        timeout: 120_000,
      });
      await new Promise((resolve) => setTimeout(resolve, 1500));
      await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());

      const timeline = await page.$("[data-testid^='order-timeline'] ol, section ol");
      if (timeline) {
        const box = await timeline.boundingBox();
        if (box) {
          const clip = await page.screenshot({
            type: "webp",
            quality: 72,
            clip: {
              x: 0,
              y: Math.max(0, box.y - 8),
              width: 360,
              height: Math.min(520, box.height + 32),
            },
          });
          await writeFile(join(OUT, `order-timeline-360-${theme}.webp`), clip);
          console.log("wrote", join(OUT, `order-timeline-360-${theme}.webp`));
        } else {
          await shot(page, `order-timeline-360-${theme}.webp`);
        }
      } else {
        await shot(page, `order-timeline-360-${theme}.webp`);
      }
      await context.close();
    }
  } finally {
    await browser.close();
    await backend.close();
  }
}

await main();