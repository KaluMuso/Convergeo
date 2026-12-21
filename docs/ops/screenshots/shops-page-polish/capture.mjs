import { copyFile, mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const VIEWPORTS = [
  { name: "360", width: 360, height: 900 },
  { name: "1280", width: 1280, height: 900 },
];
const THEMES = ["light", "dark"];

const mock = await startMockBackend({ port: 54331, role: "customer" });
const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

try {
  await mkdir(HERE, { recursive: true });
  for (const vp of VIEWPORTS) {
    for (const theme of THEMES) {
      const page = await browser.newPage();
      await page.setViewport(vp);
      await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: theme }]);
      await page.goto(`${BASE}/en/vendors`, { waitUntil: "networkidle2", timeout: 120_000 });
      const file = join(HERE, `vendors-${vp.name}-${theme}-after.webp`);
      await page.screenshot({ path: file, type: "webp", quality: 72, fullPage: true });
      await page.close();
      console.log("wrote", file);
    }
  }

  const beforeSources = [
    ["../t50/vendors-360-light.webp", "vendors-360-light-before.webp"],
    ["../t32/vendors-360-dark.webp", "vendors-360-dark-before.webp"],
    ["../t32/vendors-1280-light.webp", "vendors-1280-light-before.webp"],
    ["../t34/vendors-1280-dark.webp", "vendors-1280-dark-before.webp"],
  ];
  for (const [src, dest] of beforeSources) {
    try {
      await copyFile(join(HERE, src), join(HERE, dest));
      console.log("copied before", dest);
    } catch {
      /* optional baseline */
    }
  }
} finally {
  await browser.close();
  await mock.close();
}