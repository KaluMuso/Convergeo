// Vendor order detail — 360×780 light/dark WebP for lane C-U6.
// Run with vendor dev on :3001 and fixture env (see harness README).
//
//   node docs/ops/screenshots/c-u6-vendor-order-detail/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = HERE;
const BASE = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const ORDER_HANDOFF = "0d000000-0000-4000-8000-000000001099";
const ORDER_READY = "0d000000-0000-4000-8000-000000001098";
const MAX_BYTES = 80 * 1024;

const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

function buildOrder(id, variant) {
  const base = {
    id,
    fulfilment: "delivery",
    cod: false,
    paid: true,
    delivery_fee_ngwee: 15000,
    created_at: new Date(Date.now() - 45 * 60_000).toISOString(),
    customer_id: "c0000000-0000-4000-8000-000000000201",
    items: [
      {
        id: "i0000000-0000-4000-8000-000000000301",
        title: "Samsung Galaxy A15 128GB",
        qty: 1,
        unit_price_ngwee: 389900,
        variant_options: [],
        variant_sku: null,
      },
    ],
    timeline: [
      { id: "e1", from_status: null, to_status: "placed", note: null, created_at: new Date(Date.now() - 60 * 60_000).toISOString(), actor: "system" },
      { id: "e2", from_status: "placed", to_status: "confirmed", note: null, created_at: new Date(Date.now() - 55 * 60_000).toISOString(), actor: "vendor" },
      { id: "e3", from_status: "confirmed", to_status: "processing", note: null, created_at: new Date(Date.now() - 50 * 60_000).toISOString(), actor: "vendor" },
    ],
  };
  if (variant === "processing-handoff") {
    return {
      ...base,
      status: "processing",
      available_actions: ["ship", "ready_for_collection"],
    };
  }
  return {
    ...base,
    status: "ready",
    timeline: [
      ...base.timeline,
      {
        id: "e4",
        from_status: "processing",
        to_status: "ready",
        note: null,
        created_at: new Date(Date.now() - 45 * 60_000).toISOString(),
        actor: "vendor",
      },
    ],
    available_actions: ["ship"],
  };
}

const detailFixtures = [
  ["GET", `/vendor/orders/${ORDER_HANDOFF}`, () => buildOrder(ORDER_HANDOFF, "processing-handoff")],
  ["GET", `/vendor/orders/${ORDER_READY}`, () => buildOrder(ORDER_READY, "ready-wait")],
  ["GET", `/vendor/orders/${ORDER_HANDOFF}/delivery`, { enabled: false, dispatch: null }],
  ["GET", `/vendor/orders/${ORDER_READY}/delivery`, { enabled: false, dispatch: null }],
];

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, fullPage: true, captureBeyondViewport: true });
    if (data.length <= MAX_BYTES) return data;
  }
  throw new Error(`screenshot over ${MAX_BYTES} bytes`);
}

async function captureScene(browser, backend, phase, scene, orderId) {
  const problems = [];
  for (const theme of THEMES) {
    const context = await browser.createBrowserContext();
    const page = await context.newPage();
    await page.setViewport(VIEWPORT);
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: theme },
      { name: "prefers-reduced-motion", value: "reduce" },
    ]);
    const { name, value } = backend.sessionCookie();
    await context.setCookie({
      name,
      value,
      domain: "127.0.0.1",
      path: "/",
      httpOnly: false,
    });

    const url = `${BASE}/en/orders/${orderId}`;
    const response = await page.goto(url, { waitUntil: "networkidle2", timeout: 60_000 });
    if (!response || response.status() >= 400) {
      problems.push(`${phase}/${theme}: HTTP ${response?.status() ?? "no response"}`);
      await context.close();
      continue;
    }
    await page
      .waitForSelector('[data-testid="vendor-order-next-step"]', { timeout: 20_000 })
      .catch(() => problems.push(`${phase}/${theme}: missing next-step card`));

    if (phase === "before" && scene === "handoff") {
      await page.evaluate(() => {
        const btn = document.querySelector('[data-testid="vendor-order-action-ready_for_collection"]');
        const hint = btn?.parentElement?.querySelector("p");
        if (hint) hint.textContent = "orders.actions.after.ready_for_collection";
      });
    }
    if (phase === "before" && scene === "ready") {
      await page.evaluate(() => {
        const card = document.querySelector('[data-testid="vendor-order-next-step"]');
        const heading = card?.querySelector("h2");
        const body = heading?.nextElementSibling;
        if (heading) heading.textContent = "Waiting for the customer to collect";
        if (body) {
          body.textContent =
            "When they arrive, scan their QR code or enter their PIN on the Scan page before you hand it over.";
        }
        card?.querySelector('a[href*="/scan"]')?.remove();
      });
    }

    await new Promise((r) => setTimeout(r, 500));
    const data = await encodeWithinBudget(page);
    const file = join(OUT, `${phase}-order-${scene}-360-${theme}.webp`);
    await writeFile(file, data);
    await context.close();
  }
  return problems;
}

async function main() {
  await mkdir(OUT, { recursive: true });
  const backend = await startMockBackend({ port: 54332, extraFixtures: detailFixtures });
  backend.setRoles(["customer", "vendor"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const problems = [];
  try {
    const phase = process.env.PHASE ?? "after";
    const run = (p) => phase === p || phase === "both";
    if (run("before")) {
      problems.push(...(await captureScene(browser, backend, "before", "handoff", ORDER_HANDOFF)));
      problems.push(...(await captureScene(browser, backend, "before", "ready", ORDER_READY)));
    }
    if (run("after")) {
      problems.push(...(await captureScene(browser, backend, "after", "handoff", ORDER_HANDOFF)));
      problems.push(...(await captureScene(browser, backend, "after", "ready", ORDER_READY)));
    }
  } finally {
    await browser.close();
    await backend.close();
  }
  if (problems.length > 0) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log(`Wrote WebP captures to ${OUT}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});