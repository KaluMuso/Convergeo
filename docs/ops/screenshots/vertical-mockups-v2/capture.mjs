// Run from repo root with customer dev on :3000 (see docs/ops/screenshots/harness/README.md).
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT = __dirname;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const routes = ["v2", "v3", "v4", "v5", "v6"];

await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 360, height: 900 } });

for (const id of routes) {
  await page.goto(`${BASE}/en/ui/vertical-mockups/${id}`, { waitUntil: "networkidle" });
  await page.screenshot({ path: path.join(OUT, `vertical-mockup-${id}-360-light.webp`), type: "webp" });
}

await browser.close();
console.log(`Saved ${routes.length} shots to ${OUT}`);