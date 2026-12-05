#!/usr/bin/env node
/**
 * QA1 tap-target sweep: flags interactive controls whose layout box is < 24×24 CSS px.
 * Usage: node scripts/qa/tap-target-sweep.mjs --base https://www.staging.vergeo5.com
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { createRequire } from "node:module";

const require = createRequire(
  resolve(dirname(fileURLToPath(import.meta.url)), "../../e2e/package.json"),
);
const { chromium } = require("playwright");

const MIN_PX = 24;
const DEFAULT_ROUTES = ["/en", "/en/categories"];
/** Anonymous customer routes for QA1 tap-target reporting (shop + marketing + auth). */
const CUSTOMER_ANON_ROUTES = [
  "/en",
  "/en/categories",
  "/en/help",
  "/en/about",
  "/en/contact",
  "/en/sell",
  "/en/beta",
  "/en/legal/privacy",
  "/en/legal/terms",
  "/en/legal/returns",
  "/en/login",
  "/en/signup",
  "/en/welcome",
  "/en/deals",
  "/en/search",
  "/en/browse",
  "/en/events",
  "/en/services",
  "/en/vendors",
  "/en/cart",
  "/en/wishlist",
  "/en/compare",
  "/en/ask",
  "/en/checkout",
  "/en/calendar",
  "/en/privacy",
  "/en/terms",
];
const VIEWPORTS = [
  { name: "mobile-360", width: 360, height: 800 },
  { name: "mobile-390", width: 390, height: 844 },
  { name: "mobile-430", width: 430, height: 932 },
  { name: "tablet-768", width: 768, height: 1024 },
  { name: "desktop-1280", width: 1280, height: 900 },
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "desktop-1920", width: 1920, height: 1080 },
  { name: "desktop-2560", width: 2560, height: 1440 },
];

function parseArgs(argv) {
  let base = "http://127.0.0.1:3000";
  let out = resolve(dirname(fileURLToPath(import.meta.url)), "evidence/tap-target-sweep.json");
  let routes = null;
  const viewportNames = [];
  let includeDefaults = false;
  let customerAnon = false;

  for (let i = 2; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--base" && argv[i + 1]) {
      base = argv[++i].replace(/\/$/, "");
    } else if (arg === "--out" && argv[i + 1]) {
      out = resolve(argv[++i]);
    } else if (arg === "--route" && argv[i + 1]) {
      routes ??= [];
      routes.push(argv[++i]);
    } else if (arg === "--viewport" && argv[i + 1]) {
      viewportNames.push(argv[++i]);
    } else if (arg === "--include-defaults") {
      includeDefaults = true;
    } else if (arg === "--customer-anon") {
      customerAnon = true;
    }
  }

  if (customerAnon) {
    routes = [...CUSTOMER_ANON_ROUTES];
  } else if (routes === null) {
    routes = [...DEFAULT_ROUTES];
  } else if (includeDefaults) {
    routes = [...DEFAULT_ROUTES, ...routes];
  }

  const uniqueRoutes = [...new Set(routes.map((r) => (r.startsWith("/") ? r : `/${r}`)))];
  const viewports =
    viewportNames.length > 0
      ? VIEWPORTS.filter((vp) => viewportNames.includes(vp.name))
      : VIEWPORTS;

  return { base, out, routes: uniqueRoutes, viewports };
}

async function sweepPage(page, minPx) {
  return page.evaluate((min) => {
    const sel =
      'a, button, input, select, textarea, [role="button"], [role="link"], summary';
    const hits = [];
    for (const el of document.querySelectorAll(sel)) {
      const st = getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden" || Number(st.opacity) === 0) {
        continue;
      }
      const rect = el.getBoundingClientRect();
      if (rect.width < 1 && rect.height < 1) {
        continue;
      }
      if (rect.width < min || rect.height < min) {
        hits.push({
          tag: el.tagName.toLowerCase(),
          widthPx: Math.round(rect.width * 10) / 10,
          heightPx: Math.round(rect.height * 10) / 10,
          label: (el.getAttribute("aria-label") || el.textContent || "")
            .trim()
            .replace(/\s+/g, " ")
            .slice(0, 80),
          testId: el.getAttribute("data-testid"),
          href: el.getAttribute("href"),
        });
      }
    }
    return hits;
  }, minPx);
}

async function safeSweep(page, minPx) {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => {});
      return await sweepPage(page, minPx);
    } catch (error) {
      if (attempt === 2) {
        throw error;
      }
      await page.waitForTimeout(750);
    }
  }
  return [];
}

async function main() {
  const { base, out, routes, viewports } = parseArgs(process.argv);
  const browser = await chromium.launch();
  const report = {
    generatedAt: new Date().toISOString(),
    base,
    minPx: MIN_PX,
    anonymous: true,
    routes,
    viewports: viewports.map((vp) => vp.name),
    pages: [],
    errors: [],
  };

  for (const vp of viewports) {
    const page = await browser.newPage({ viewport: { width: vp.width, height: vp.height } });
    for (const route of routes) {
      const url = `${base}${route.startsWith("/") ? route : `/${route}`}`;
      try {
        await page.goto(url, { waitUntil: "domcontentloaded", timeout: 120_000 });
        await page.waitForTimeout(1_500);
        const violations = await safeSweep(page, MIN_PX);
        report.pages.push({
          viewport: vp.name,
          route,
          violationCount: violations.length,
          violations,
        });
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        report.errors.push({ viewport: vp.name, route, message });
        report.pages.push({
          viewport: vp.name,
          route,
          violationCount: 0,
          violations: [],
          skipped: true,
        });
      }
    }
    await page.close();
  }

  await browser.close();

  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, `${JSON.stringify(report, null, 2)}\n`);

  const byRoute = {};
  let total = 0;
  for (const row of report.pages) {
    if (row.skipped) {
      continue;
    }
    byRoute[row.route] = (byRoute[row.route] ?? 0) + row.violationCount;
    total += row.violationCount;
  }

  console.log(JSON.stringify({ total, byRoute, errors: report.errors, out }, null, 2));
  process.exit(report.errors.length > 0 ? 1 : 0);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});