// Vendor payouts export UI — 360px light/dark before & after.
import { execSync } from "node:child_process";
import { mkdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "../../../..");
const PAYOUTS_VIEW = "apps/vendor/app/[locale]/payouts/_components/payouts-view.tsx";
const BASE = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";

async function captureDir(browser, backend, outDir, theme) {
  await mkdir(outDir, { recursive: true });
  const context = await browser.createBrowserContext();
  const page = await context.newPage();
  const cookie = backend.sessionCookie();
  await context.setCookie({ ...cookie, url: BASE, sameSite: "Lax" });
  await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
  await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: theme }]);
  await page.goto(`${BASE}/en/payouts`, { waitUntil: "networkidle2", timeout: 120_000 });
  await page.evaluate((t) => {
    document.documentElement.setAttribute("data-theme", t);
  }, theme);
  await page.waitForSelector('[data-testid="payouts-earned"]', { timeout: 90_000 });
  const file = join(outDir, `payouts-360-${theme}.webp`);
  await page.screenshot({
    path: file,
    type: "webp",
    quality: 72,
    fullPage: true,
  });
  await context.close();
  console.log("wrote", file);
}

const STASH_LABEL = "vendor-orders-payouts-export-before";

const backend = await startMockBackend({ port: 54332 });
backend.setRoles(["vendor"]);

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

try {
  let stashed = false;
  try {
    execSync(`git stash push -m "${STASH_LABEL}" -q -- ${PAYOUTS_VIEW}`, { cwd: REPO });
    stashed = true;
  } catch {
    stashed = false;
  }
  await captureDir(browser, backend, join(HERE, "before"), "light");
  await captureDir(browser, backend, join(HERE, "before"), "dark");
  if (stashed) {
    const stashRef = `stash^{/${STASH_LABEL}}`;
    execSync(`git stash apply -q ${stashRef}`, { cwd: REPO });
    execSync(`git stash drop -q ${stashRef}`, { cwd: REPO });
    await new Promise((resolve) => setTimeout(resolve, 5_000));
  }
  await captureDir(browser, backend, join(HERE, "after"), "light");
  await captureDir(browser, backend, join(HERE, "after"), "dark");
} finally {
  await browser.close();
  await backend.close();
}