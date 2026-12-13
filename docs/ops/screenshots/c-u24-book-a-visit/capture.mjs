// Book a visit pilot — 360×780 light/dark WebP (Lane C-U24).
//
//   node docs/ops/screenshots/c-u24-book-a-visit/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const PATH = "/en/book-a-visit";
const MAX_BYTES = 80 * 1024;
const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= MAX_BYTES) return data;
  }
  return page.screenshot({ type: "webp", quality: 28, captureBeyondViewport: false });
}

async function setTheme(page, theme) {
  await page.evaluate((t) => {
    document.documentElement.dataset.theme = t;
  }, theme);
}

const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-setuid-sandbox"],
});

try {
  await mkdir(HERE, { recursive: true });
  const page = await browser.newPage();
  await page.setViewport(VIEWPORT);

  for (const theme of THEMES) {
    await page.goto(`${BASE}${PATH}`, { waitUntil: "networkidle0", timeout: 120_000 });
    await page.waitForSelector('[data-testid="book-a-visit-methods"]');
    await setTheme(page, theme);
    await new Promise((r) => setTimeout(r, 200));
    const bytes = await encodeWithinBudget(page);
  const name = `book-a-visit-360-${theme}.webp`;
    await writeFile(join(HERE, name), bytes);
    process.stdout.write(`${name} (${bytes.length} bytes)\n`);
  }
} finally {
  await browser.close();
}