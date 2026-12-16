import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const here = path.dirname(fileURLToPath(import.meta.url));
const fixture = path.join(here, "fixture.html");
const outDir = here;

async function shot(browser, name, query) {
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 640, deviceScaleFactor: 2 });
  await page.goto(`file://${fixture}?${query}`, { waitUntil: "networkidle0" });
  await page.screenshot({ path: path.join(outDir, name), type: "png" });
  await page.close();
}

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
await mkdir(outDir, { recursive: true });
await shot(browser, "commission-category-light-360.png", "");
await shot(browser, "commission-founding-light-360.png", "founding=1");
await shot(browser, "commission-category-dark-360.png", "theme=dark");
await shot(browser, "commission-founding-dark-360.png", "theme=dark&founding=1");
await browser.close();