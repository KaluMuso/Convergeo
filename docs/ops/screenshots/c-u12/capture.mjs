/**
 * Status-chip fixture screenshots (360px) for C-U12 before/after.
 * Usage: node docs/ops/screenshots/c-u12/capture.mjs <out-dir> [before|after]
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { createRequire } from "node:module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../../../..");
const require = createRequire(path.join(REPO_ROOT, "e2e/package.json"));
const { chromium } = require("playwright");
const BASE_CSS = path.join(REPO_ROOT, "packages/ui/src/styles/base.css");
const OUT_DIR = path.resolve(process.argv[2] ?? path.join(__dirname, "before"));
const LABEL = process.argv[3] ?? "fixture";

const html = `<!DOCTYPE html>
<html lang="en" data-accent="mono">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <style>
    ${fs.readFileSync(BASE_CSS, "utf8")}
    body {
      margin: 0;
      padding: 16px;
      font-family: var(--font-body);
      background: var(--bg);
      color: var(--text);
    }
    h1 { font-size: 14px; margin: 0 0 12px; color: var(--text-2); font-weight: 600; }
    .row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 16px; }
    .chip {
      display: inline-flex;
      min-height: 24px;
      align-items: center;
      border-radius: var(--r-pill);
      border: 1px solid var(--warning);
      background: color-mix(in srgb, var(--warning) 10%, transparent);
      color: var(--warning-text, var(--warning));
      padding: 2px 10px;
      font-size: 12px;
      font-weight: 500;
      line-height: 1.35;
    }
    .chip--after { color: var(--warning-ink); }
  </style>
</head>
<body>
  <h1>C-U12 status chip (${LABEL})</h1>
  <div class="row">
    <span class="chip${LABEL === "after" ? " chip--after" : ""}">Needs action</span>
    <span class="chip${LABEL === "after" ? " chip--after" : ""}">Placed</span>
  </div>
</body>
</html>`;

async function shot(page, name) {
  await page.setContent(html, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(200);
  fs.mkdirSync(OUT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(OUT_DIR, name), fullPage: true });
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 360, height: 640 } });
  const page = await context.newPage();

  await page.evaluate(() => document.documentElement.removeAttribute("data-theme"));
  await page.emulateMedia({ colorScheme: "light" });
  await shot(page, `${LABEL}-light-360.png`);

  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  await page.emulateMedia({ colorScheme: "dark" });
  await shot(page, `${LABEL}-dark-360.png`);

  await browser.close();
  console.log("Wrote screenshots to", OUT_DIR);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});