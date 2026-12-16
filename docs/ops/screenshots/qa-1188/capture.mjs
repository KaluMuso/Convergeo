// Vendor onboarding KYC step — 360×780 light/dark WebP for QA-1 #1188.
// Requires vendor dev on :3001 with fixture env (see README.md).
//
//   node docs/ops/screenshots/qa-1188/capture.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { SUBJECT, startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = HERE;
const BASE = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const MAX_BYTES = 80 * 1024;
const OLD_HEADING = "Check your ID (T1 verification)";

const VIEWPORT = { width: 360, height: 780, isMobile: true, hasTouch: true };
const THEMES = ["light", "dark"];

const ONBOARDING_DRAFT = {
  application_status: "draft",
  vendor_status: "draft",
  kyc_tier: null,
  kyc_record_id: null,
  kyc_record_status: null,
  tier: null,
  doc_storage_paths: [],
  momo_name_match: null,
  reviewer_notes: null,
  archetype: "electronics",
  business_archetype: "registered_retailer",
  business_name: "Lusaka Test Shop",
  created: false,
  vendor_id: "5a1e0000-0000-4000-8000-000000000199",
};

const kycFixtures = [
  ["GET", "/kyc/status", ONBOARDING_DRAFT],
  ["POST", "/kyc/bootstrap", ONBOARDING_DRAFT],
  ["PATCH", "/kyc/draft", ONBOARDING_DRAFT],
];

const DRAFT_STORAGE = {
  step: 1,
  businessName: "Lusaka Test Shop",
  businessCategory: "electronics",
  businessArchetype: "registered_retailer",
  legalName: "",
  momoPhone: "",
  nrcPath: null,
  selfiePath: null,
};

async function encodeWithinBudget(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= MAX_BYTES) return data;
  }
  throw new Error(`screenshot over ${MAX_BYTES} bytes`);
}

async function capturePhase(browser, backend, phase, headingOverride) {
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
    await page.evaluateOnNewDocument((draft, userId) => {
      const key = `vergeo5-vendor-onboarding:${userId}`;
      window.localStorage.setItem(key, JSON.stringify(draft));
    }, DRAFT_STORAGE, SUBJECT);

    const response = await page.goto(`${BASE}/en/onboarding`, { waitUntil: "networkidle2", timeout: 60_000 });
    if (!response || response.status() >= 400) {
      problems.push(`${phase}/${theme}: HTTP ${response?.status() ?? "no response"}`);
      await context.close();
      continue;
    }
    const heading = await page.waitForSelector("h1", { timeout: 15_000 }).catch(() => null);
    if (!heading) {
      problems.push(`${phase}/${theme}: missing h1`);
      await context.close();
      continue;
    }
    if (headingOverride) {
      await page.evaluate((text) => {
        const h1 = document.querySelector("h1");
        if (h1) h1.textContent = text;
      }, headingOverride);
    }
    const data = await encodeWithinBudget(page);
    const file = join(OUT, `${phase}-kyc-step-360-${theme}.webp`);
    await writeFile(file, data);
    await context.close();
  }
  return problems;
}

async function main() {
  await mkdir(OUT, { recursive: true });
  const backend = await startMockBackend({ port: 54332, extraFixtures: kycFixtures });
  backend.setRoles(["customer"]);
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const problems = [];
  try {
    problems.push(...(await capturePhase(browser, backend, "before", OLD_HEADING)));
    problems.push(...(await capturePhase(browser, backend, "after", null)));
  } finally {
    await browser.close();
    await backend.close();
  }
  if (problems.length > 0) {
    console.error(problems.join("\n"));
    process.exit(1);
  }
  console.log(`Wrote ${THEMES.length * 2} WebP files to ${OUT}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});