// Quick-list tab on /en/listings/new — 360×780 light + dark (before/after task f).
// Run from repo root with vendor dev on :3001 and harness mock on :54332 (see harness README).
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = process.env.OUT_DIR ?? __dirname;
const VARIANT = process.env.VARIANT ?? "after";
const VENDOR_URL = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const MOCK_PORT = Number(process.env.MOCK_PORT ?? 54332);

const viewports = [
  { theme: "light", suffix: "light" },
  { theme: "dark", suffix: "dark" },
];

async function encodeWebp(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 80_000) return data;
  }
  throw new Error("screenshot over 80KB budget");
}

async function main() {
  const mock = await startMockBackend({ port: MOCK_PORT, log: false });
  mock.setRoles(["customer", "vendor"]);

  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });

  const cookie = mock.sessionCookie();
  await page.setCookie({
    name: cookie.name,
    value: cookie.value,
    url: VENDOR_URL,
  });

  await page.goto(`${VENDOR_URL}/en/listings/new`, { waitUntil: "networkidle0", timeout: 120_000 });

  await page.waitForSelector('button[role="tab"]', { timeout: 60_000 });
  await page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll('button[role="tab"]'));
    const match = tabs.find((tab) => tab.textContent?.includes("One-off item"));
    if (!match) throw new Error("Quick list tab not found");
    match.click();
  });
  await page.waitForFunction(
    () =>
      document.querySelector('[data-testid="listing-fields-quick"]') ??
      document.querySelector('button[role="tab"][aria-selected="true"]')?.textContent?.includes(
        "One-off",
      ),
    { timeout: 60_000 },
  );

  await mkdir(OUT_DIR, { recursive: true });

  for (const { theme, suffix } of viewports) {
    await page.evaluate((t) => {
      document.documentElement.dataset.theme = t;
    }, theme);
    const bytes = await encodeWebp(page);
    const name = `quick-list-360-${suffix}-${VARIANT}.webp`;
    await writeFile(path.join(OUT_DIR, name), bytes);
    console.log(`wrote ${name} (${bytes.length} bytes)`);
  }

  await browser.close();
  mock.close();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});