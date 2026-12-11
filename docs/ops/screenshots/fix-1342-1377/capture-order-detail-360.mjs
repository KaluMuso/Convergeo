#!/usr/bin/env node
/** 360px capture for #1377 — vendor order detail short heading (see harness README for vendor dev env). */
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ORDER_ID = "0d000000-0000-4000-8000-000000001041";
const VENDOR_URL = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";

async function main() {
  const backend = await startMockBackend({ port: 54332 });
  backend.setRoles(["customer", "vendor"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    const { name, value } = backend.sessionCookie();
    await page.setCookie({
      name,
      value,
      domain: "127.0.0.1",
      path: "/",
      httpOnly: false,
      secure: false,
      sameSite: "Lax",
    });
    await page.goto(`${VENDOR_URL}/en/orders/${ORDER_ID}`, {
      waitUntil: "networkidle0",
      timeout: 120_000,
    });
    await page.waitForSelector('[data-testid="vendor-order-heading"]', { timeout: 60_000 });
    const heading = await page.$eval(
      '[data-testid="vendor-order-heading"]',
      (node) => node.textContent ?? "",
    );
    if (heading.includes(ORDER_ID)) {
      throw new Error("heading still shows the full UUID");
    }
    const data = await page.screenshot({ type: "webp", quality: 72 });
    await mkdir(HERE, { recursive: true });
    const out = join(HERE, "vendor-order-detail-heading-360.webp");
    await writeFile(out, data);
    console.log(`Wrote ${out} (heading: ${heading.trim()})`);
  } finally {
    await browser.close();
    await backend.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});