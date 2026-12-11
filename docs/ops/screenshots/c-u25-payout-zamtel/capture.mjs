// Seller payout method — Zamtel hidden behind payout_zamtel_enabled (missing row = off).
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = process.env.OUT_DIR ?? __dirname;
const VENDOR_URL = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const MOCK_PORT = Number(process.env.MOCK_PORT ?? 54332);

const SAVED_ZAMTEL_PAYOUTS = {
  escrow_held_ngwee: 0,
  released_available_ngwee: 218450,
  paid_out_ngwee: 0,
  payouts_blocked: false,
  payouts_paused: false,
  payout_hold_until: null,
  payout_msisdn: "260951234567",
  payout_rail: "zamtel",
};

async function encodeWebp(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 80_000) return data;
  }
  throw new Error("screenshot over 80KB budget");
}

async function captureScenario({ mock, namePrefix }) {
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

  await page.goto(`${VENDOR_URL}/en/payouts/method`, {
    waitUntil: "networkidle0",
    timeout: 120_000,
  });
  await page.waitForSelector('[data-testid="payout-rail-select"]', { timeout: 60_000 });

  await mkdir(OUT_DIR, { recursive: true });

  for (const theme of ["light", "dark"]) {
    await page.evaluate((t) => {
      document.documentElement.dataset.theme = t;
    }, theme);
    const bytes = await encodeWebp(page);
    const file = `${namePrefix}-360-${theme}.webp`;
    await writeFile(path.join(OUT_DIR, file), bytes);
    console.log(`wrote ${file} (${bytes.length} bytes)`);
  }

  await browser.close();
}

async function main() {
  await mkdir(OUT_DIR, { recursive: true });

  let mock = await startMockBackend({ port: MOCK_PORT, log: false });
  mock.setRoles(["customer", "vendor"]);
  await captureScenario({ mock, namePrefix: "payout-method" });
  await mock.close();

  mock = await startMockBackend({
    port: MOCK_PORT,
    log: false,
    extraFixtures: [["GET", "/vendor/payouts", SAVED_ZAMTEL_PAYOUTS]],
  });
  mock.setRoles(["customer", "vendor"]);
  await captureScenario({ mock, namePrefix: "payout-method-saved-zamtel" });
  await mock.close();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});