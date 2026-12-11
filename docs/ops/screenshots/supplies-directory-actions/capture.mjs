/**
 * 360px light/dark WebP of supplies (v2 black chrome) and directory header actions.
 * Start the customer app first, pointed at this script's mock (port 54331):
 *
 *   NEXT_PUBLIC_DEPLOYMENT_PLANE=development \
 *   NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54331 \
 *   NEXT_PUBLIC_SUPABASE_ANON_KEY=local-screenshot-fixture \
 *   NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:54331 \
 *   NEXT_PUBLIC_VERGEO_API_URL=http://127.0.0.1:54331 \
 *   pnpm --filter customer dev
 */
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const MAX_BYTES = 80 * 1024;

const LISTING_ID = "cement-50kg";

const STOREFRONT = {
  free_delivery_threshold_ngwee: 150_000,
  low_stock_threshold: 5,
  coupons_enabled: false,
  gift_orders_enabled: false,
  birthday_greetings_enabled: false,
  services_live: false,
  events_live: false,
  vertical_shell_v2: true,
  booking_slots_live: false,
  classifieds_live: false,
  supplies_calculator: true,
};

const SEARCH = {
  results: [
    {
      entity_kind: "listing",
      entity_id: LISTING_ID,
      title: "Cement 50kg",
      slug: "cement-50kg",
      price_min_ngwee: 18_500,
    },
  ],
};

const VENDOR = {
  vendor: {
    id: "v1",
    slug: "kabwata-hardware",
    display_name: "Kabwata Hardware",
    description: "Cement, roofing sheets and bulk hardware for Lusaka sites.",
    logo_url: null,
    cover_url: null,
    whatsapp_msisdn: "260971234567",
    preferred_badge: true,
    kyc_tier: 2,
    commercial_tier: null,
    verified: true,
    order_count: 40,
    location: {
      landmark: "Kabwata Market",
      lat: -15.44,
      lng: 28.3,
      hours: {},
      schedule: [{ day: "fri", opens: "08:00", closes: "17:00" }],
    },
    locations: [
      {
        landmark: "Kabwata Market",
        lat: -15.44,
        lng: 28.3,
        hours: {},
        schedule: [{ day: "fri", opens: "08:00", closes: "17:00" }],
      },
    ],
    created_at: "2025-01-01T00:00:00Z",
    brand_theme: null,
  },
  listings: [],
  services: [],
  events: [],
  reviews_summary: { rating_avg: 4.6, rating_count: 18 },
  clips: [],
  offers: [],
  offers_enabled: false,
};

const ROUTES = [
  { name: "supplies-list", path: "/en/supplies" },
  { name: "supplies-detail", path: `/en/supplies/${LISTING_ID}` },
  { name: "directory-actions", path: "/en/v/kabwata-hardware" },
];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= MAX_BYTES) return data;
  }
  throw new Error(`screenshot over ${MAX_BYTES} bytes`);
}

const backend = await startMockBackend({
  port: 54331,
  log: true,
  extraFixtures: [
    ["GET", "/public/config/storefront", STOREFRONT],
    ["GET", "/search", SEARCH],
    ["GET", "/business/status", { eligible: true, status: "verified" }],
    ["GET", "/directory/kabwata-hardware", VENDOR],
  ],
});
backend.setRoles(["customer"]);

const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
  executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || undefined,
});

try {
  await mkdir(HERE, { recursive: true });
  for (const route of ROUTES) {
    for (const theme of ["light", "dark"]) {
      const context = await browser.createBrowserContext();
      const page = await context.newPage();
      await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2, isMobile: true });
      await page.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: theme },
        { name: "prefers-reduced-motion", value: "reduce" },
      ]);
      const cookie = backend.sessionCookie();
      await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
      await page.goto(`${BASE}${route.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
      await page.waitForSelector("main", { timeout: 30_000 });
      await new Promise((resolve) => setTimeout(resolve, 800));
      await page.evaluate(() => document.querySelector("nextjs-portal")?.remove());
      const data = await encodeWithinBudget(page);
      const file = `${route.name}-360-${theme}.webp`;
      await writeFile(path.join(HERE, file), data);
      console.log(`${file} ${(data.length / 1024).toFixed(1)} KB ${page.url()}`);
      await context.close();
    }
  }
} finally {
  await browser.close();
  if (backend.unhandled.size > 0) {
    console.log("Unfixtured API calls:");
    for (const [key, count] of backend.unhandled) console.log(`  ${key} ×${count}`);
  }
  await backend.close();
}
