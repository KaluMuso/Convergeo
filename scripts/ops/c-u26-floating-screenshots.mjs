/**
 * Lane C-U26 evidence: 360px light/dark FAB + utility bar (no X on chrome).
 * Prereq: customer dev on :3000 with NEXT_PUBLIC_SOCIAL_* (incl. TWITTER) set.
 * Run: node scripts/ops/c-u26-floating-screenshots.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = path.join(__dirname, "../../docs/ops/screenshots/c-u26");
const BASE = process.env.C_U26_BASE_URL ?? "http://127.0.0.1:3000";

async function waitForFab(page) {
  await page.waitForSelector('[data-testid="fab-ask"]', { timeout: 60_000 });
}

async function setTheme(page, theme) {
  await page.evaluate((next) => {
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem("vergeo5-theme", next);
  }, theme);
}

async function shot(page, name) {
  const out = path.join(OUT_DIR, name);
  await page.screenshot({ path: out, type: "webp", fullPage: false });
  console.log("wrote", path.relative(path.join(__dirname, "../.."), out));
}

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 800, deviceScaleFactor: 2 });

  for (const theme of ["light", "dark"]) {
    await page.goto(`${BASE}/en`, { waitUntil: "networkidle2", timeout: 120_000 });
    await waitForFab(page);
    await setTheme(page, theme);
    await shot(page, `home-fab-${theme}-360px.webp`);
    const toggle = await page.$('[data-testid="fab-footer-toggle"]');
    if (toggle) {
      const box = await toggle.boundingBox();
      if (box && box.height > 0 && box.width > 0) {
        throw new Error(`Expected fab-footer-toggle hidden at 360px (${theme})`);
      }
    }
  }

  for (const theme of ["light", "dark"]) {
    await page.goto(`${BASE}/en/search`, { waitUntil: "networkidle2", timeout: 120_000 });
    await page.waitForSelector('[data-testid="top-utility-bar"]', { timeout: 60_000 });
    await setTheme(page, theme);
    const clip = await page.evaluate(() => {
      const bar = document.querySelector('[data-testid="top-utility-bar"]');
      if (!bar) return null;
      const r = bar.getBoundingClientRect();
      return { x: r.x, y: r.y, width: r.width, height: r.height };
    });
    if (!clip) throw new Error("utility bar missing");
    // X link removed (King 11 Dec); this stays as a regression check that it never returns.
    const hasX = await page.evaluate(() => {
      const nav = document.querySelector('[data-testid="top-utility-bar"] nav[aria-label]');
      if (!nav) return false;
      return Boolean(
        [...nav.querySelectorAll("a[href]")].some((a) => /x\.com|twitter\.com/i.test(a.href)),
      );
    });
    if (hasX) throw new Error(`X link should not render in utility bar (${theme})`);
    await page.screenshot({
      path: path.join(OUT_DIR, `utility-bar-${theme}-360px.webp`),
      type: "webp",
      clip,
    });
    console.log(`wrote docs/ops/screenshots/c-u26/utility-bar-${theme}-360px.webp`);
  }

  await browser.close();
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});