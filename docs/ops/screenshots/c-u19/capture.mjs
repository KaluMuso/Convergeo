// Vendor shell + admin KYC queue at 360×780 light/dark (lane C-U19).
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = process.env.OUT_DIR ?? __dirname;
const VENDOR_URL = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const ADMIN_URL = process.env.ADMIN_URL ?? "http://127.0.0.1:3002";
const MOCK_PORT = Number(process.env.MOCK_PORT ?? 54333);

const viewports = [
  { theme: "light", suffix: "light" },
  { theme: "dark", suffix: "dark" },
];

async function encodeWebp(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 120_000) return data;
  }
  throw new Error("screenshot over budget");
}

async function setTheme(page, theme) {
  await page.evaluate((t) => {
    document.documentElement.dataset.theme = t;
  }, theme);
}

async function main() {
  const mock = await startMockBackend({ port: MOCK_PORT, log: false });
  mock.setRoles(["customer", "vendor", "admin"]);

  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });

  const cookie = mock.sessionCookie();
  await mkdir(OUT_DIR, { recursive: true });

  for (const base of [
    { url: VENDOR_URL, path: "/en/orders", prefix: "vendor-shell" },
    { url: ADMIN_URL, path: "/en/kyc", prefix: "admin-kyc-sla" },
  ]) {
    await page.setCookie({
      name: cookie.name,
      value: cookie.value,
      url: base.url,
    });
    await page.goto(`${base.url}${base.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
    for (const { theme, suffix } of viewports) {
      await setTheme(page, theme);
      const bytes = await encodeWebp(page);
      const name = `${base.prefix}-360-${suffix}.webp`;
      await writeFile(path.join(OUT_DIR, name), bytes);
      console.log(`wrote ${name} (${bytes.length} bytes)`);
    }
  }

  await browser.close();
  mock.close();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});