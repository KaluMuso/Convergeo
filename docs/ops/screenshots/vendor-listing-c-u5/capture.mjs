// Fulfilment options on quick-list + edit delete affordance — 360×780 light/dark.
// VARIANT=before|after. Vendor dev on :3001, harness mock on :54332.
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
const TARGET = process.env.TARGET ?? "quick-list-fulfilment";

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

async function openQuickListFulfilment(page) {
  await page.goto(`${VENDOR_URL}/en/listings/new`, { waitUntil: "networkidle0", timeout: 120_000 });
  await page.waitForSelector('button[role="tab"]', { timeout: 60_000 });
  await page.evaluate(() => {
    const tabs = Array.from(document.querySelectorAll('button[role="tab"]'));
    const match = tabs.find((tab) => tab.textContent?.includes("One-off item"));
    if (!match) throw new Error("Quick list tab not found");
    match.click();
  });
  await page.evaluate(() => {
    const toggle = Array.from(document.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("More details"),
    );
    toggle?.click();
  });
  await page.waitForFunction(
    () => document.body.textContent?.includes("How can buyers get this item"),
    { timeout: 60_000 },
  );
  const anchor = await page.$("text/How can buyers get this item");
  if (anchor) {
    await page.evaluate((el) => el.scrollIntoView({ block: "center" }), anchor);
  }
}

async function openEditDelete(page, openDialog) {
  await page.goto(`${VENDOR_URL}/en/listings/11500000-0000-4000-8000-000000000401/edit`, {
    waitUntil: "networkidle0",
    timeout: 120_000,
  });
  await page.waitForSelector('button[type="button"]', { timeout: 60_000 });
  const deleteBtn = await page.waitForFunction(
    () => {
      const buttons = Array.from(document.querySelectorAll("button"));
      return buttons.find((b) => b.textContent?.includes("Delete listing")) ?? null;
    },
    { timeout: 60_000 },
  );
  const el = deleteBtn.asElement();
  if (!el) throw new Error("Delete listing button not found");
  await page.evaluate((node) => node.scrollIntoView({ block: "center" }), el);
  if (openDialog) {
    await el.click();
    await page.waitForSelector('[data-testid="listing-delete-confirm-confirm"]', {
      timeout: 30_000,
    });
  }
}

async function main() {
  const editListingId = "11500000-0000-4000-8000-000000000401";
  const editListing = {
    id: editListingId,
    title: "Samsung Galaxy A15 128GB — Blue Black",
    product_id: null,
    price_ngwee: 389900,
    compare_at_ngwee: 419900,
    product_class: "A",
    sale_unit: "each",
    unit_step_milli: 1000,
    min_steps: 1,
    condition: "new",
    defect_notes: null,
    condition_detail: null,
    fulfilment_mode: "stocked",
    fulfilment_options: ["lusaka_delivery", "pickup_shop"],
    lead_time_days: null,
    vendor_capacity_per_week: null,
    stock_mode: "tracked",
    stock_qty: 8,
    wholesale: false,
    moq: 1,
    price_tiers: null,
    returnable: true,
    return_window_hours: 72,
    status: "active",
    images: [
      {
        id: "1a900000-0000-4000-8000-000000000401",
        cloudinary_public_id: "demo/categories/mobile-phones",
        position: 0,
      },
    ],
  };
  const editExtras =
    TARGET === "edit-delete"
      ? [
          ["GET", `/vendor/listings/${editListingId}`, editListing],
          [
            "GET",
            `/vendor/listings/${editListingId}/stock`,
            {
              ...editListing,
              listing_id: editListingId,
              branch_tracked: false,
              branches: [],
            },
          ],
          [
            "GET",
            `/vendor/listings/${editListingId}/variants`,
            {
              listing_id: editListingId,
              listing_price_ngwee: editListing.price_ngwee,
              stock_mode: "tracked",
              groups: [],
              variants: [],
            },
          ],
        ]
      : [];

  const mock = await startMockBackend({ port: MOCK_PORT, log: false, extraFixtures: editExtras });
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

  if (TARGET === "edit-delete") {
    await openEditDelete(page, VARIANT === "after");
  } else {
    await openQuickListFulfilment(page);
  }

  await mkdir(OUT_DIR, { recursive: true });

  const prefix =
    TARGET === "edit-delete" ? "listing-edit-delete-360" : "listing-fulfilment-360";

  for (const { theme, suffix } of viewports) {
    await page.evaluate((t) => {
      document.documentElement.dataset.theme = t;
    }, theme);
    const bytes = await encodeWebp(page);
    const name = `${prefix}-${suffix}-${VARIANT}.webp`;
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