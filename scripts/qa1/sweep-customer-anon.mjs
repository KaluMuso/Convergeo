#!/usr/bin/env node
/**
 * Anonymous customer sweep — broken images + undersized tap targets.
 * Usage:
 *   QA_SWEEP_BASE_URL=https://<staging-customer> node scripts/qa1/sweep-customer-anon.mjs
 *   node scripts/qa1/sweep-customer-anon.mjs --write docs/qa1/sweep-latest.json
 *
 * Requires: `pnpm exec playwright install chromium` from repo root (or e2e package).
 */

import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const e2eRoot = resolve(dirname(fileURLToPath(import.meta.url)), "../../e2e");
const { chromium } = require(resolve(e2eRoot, "node_modules/playwright"));

const MIN_TAP_PX = 24;
const BASE =
  process.env.QA_SWEEP_BASE_URL?.replace(/\/$/, "") ||
  process.env.E2E_BASE_URL?.replace(/\/$/, "") ||
  "http://127.0.0.1:3000";

const VIEWPORTS = [
  { name: "360x800", width: 360, height: 800 },
  { name: "390x844", width: 390, height: 844 },
  { name: "430x932", width: 430, height: 932 },
  { name: "768x1024", width: 768, height: 1024 },
  { name: "1024x768", width: 1024, height: 768 },
  { name: "1280x800", width: 1280, height: 800 },
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1920x1080", width: 1920, height: 1080 },
];

const ROUTES = [
  "/en",
  "/en/categories",
  "/en/search",
  "/en/cart",
  "/en/account",
  "/en/help",
];

const writeArg = process.argv.indexOf("--write");
const outPath =
  writeArg >= 0 ? resolve(process.argv[writeArg + 1] ?? "docs/qa1/sweep-latest.json") : null;

const sweepAt = new Date().toISOString();
const report = {
  schema: "qa1-customer-anon-sweep-v1",
  sweptAt: sweepAt,
  baseUrl: BASE,
  minTapPx: MIN_TAP_PX,
  viewports: VIEWPORTS.map((v) => v.name),
  routes: ROUTES,
  pages: [],
  totals: {
    brokenImages: 0,
    undersizedTapTargets: 0,
  },
};

function rectOk(rect) {
  return (
    rect.width > 0 &&
    rect.height > 0 &&
    rect.width >= MIN_TAP_PX &&
    rect.height >= MIN_TAP_PX
  );
}

async function measurePage(page, route, viewport) {
  await page.setViewportSize({ width: viewport.width, height: viewport.height });
  const url = `${BASE}${route}`;
  const response = await page.goto(url, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.waitForTimeout(800);

  const brokenImages = await page.evaluate(() => {
    const imgs = Array.from(document.querySelectorAll("img"));
  return imgs
      .filter((img) => {
        const hidden =
          img.offsetParent === null &&
          !img.getAttribute("data-broken") &&
          getComputedStyle(img).visibility === "hidden";
        if (hidden) return false;
        const box = img.getBoundingClientRect();
        if (box.width < 4 || box.height < 4) return false;
        return !img.complete || img.naturalWidth === 0;
      })
      .map((img) => ({
        src: (img.currentSrc || img.src || "").slice(0, 200),
        alt: img.alt?.slice(0, 80) ?? "",
      }));
  });

  const undersized = await page.evaluate((minPx) => {
    const sel =
      'a[href], button:not([disabled]), input:not([type="hidden"]), select, textarea, [role="button"], [role="link"], summary';
    const out = [];
    for (const el of document.querySelectorAll(sel)) {
      const style = getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden" || style.pointerEvents === "none") {
        continue;
      }
      if (el.classList.contains("sr-only")) {
        continue;
      }
      const rect = el.getBoundingClientRect();
      if (rect.width < 4 && rect.height < 4) {
        continue;
      }
      if (rect.width <= 0 || rect.height <= 0) continue;
      if (rect.bottom < 0 || rect.top > window.innerHeight) continue;
      if (rect.width >= minPx && rect.height >= minPx) continue;
      const label =
        el.getAttribute("aria-label") ||
        el.getAttribute("title") ||
        (el.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 60);
      out.push({
        tag: el.tagName.toLowerCase(),
        w: Math.round(rect.width),
        h: Math.round(rect.height),
        label,
      });
    }
    return out.slice(0, 40);
  }, MIN_TAP_PX);

  return {
    route,
    viewport: viewport.name,
    status: response?.status() ?? null,
    brokenImages,
    undersizedTapTargets: undersized,
    counts: {
      brokenImages: brokenImages.length,
      undersizedTapTargets: undersized.length,
    },
  };
}

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext();
const page = await context.newPage();

try {
  for (const route of ROUTES) {
    for (const viewport of VIEWPORTS) {
      const entry = await measurePage(page, route, viewport);
      report.pages.push(entry);
      report.totals.brokenImages += entry.counts.brokenImages;
      report.totals.undersizedTapTargets += entry.counts.undersizedTapTargets;
    }
  }
} finally {
  await browser.close();
}

const text = JSON.stringify(report, null, 2);
if (outPath) {
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, `${text}\n`, "utf8");
  console.log(`Wrote ${outPath}`);
}

console.log(text);
console.error(
  `TOTAL brokenImages=${report.totals.brokenImages} undersizedTapTargets=${report.totals.undersizedTapTargets}`,
);

process.exit(
  report.totals.brokenImages > 0 || report.totals.undersizedTapTargets > 0 ? 1 : 0,
);