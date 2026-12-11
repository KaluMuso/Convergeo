/**
 * Customer chrome fixture screenshots (360px light + dark) for C-U27 before/after.
 * Usage: node docs/ops/screenshots/c-u27-customer/capture.mjs <out-dir> [before|after]
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "../../../..");
const require = createRequire(path.join(REPO_ROOT, "package.json"));
const puppeteer = require("puppeteer");
const BASE_CSS = path.join(REPO_ROOT, "packages/ui/src/styles/base.css");
const OUT_DIR = path.resolve(process.argv[2] ?? path.join(__dirname, "before"));
const LABEL = process.argv[3] ?? "fixture";
const useGlass = LABEL === "before";

const headerClass = useGlass ? "v-glass v-glass--bar" : "v-chrome v-chrome--bar";
const bottomClass = useGlass
  ? "v-glass v-glass--bar v-glass--bar-bottom"
  : "v-chrome v-chrome--bar v-chrome--bar-bottom";
const sidebarClass = useGlass ? "v-glass v-glass--overlay" : "v-chrome v-chrome--sidebar";
const ctaStyle = useGlass
  ? "background:var(--primary);color:var(--primary-btn-fg)"
  : "";

const html = `<!DOCTYPE html>
<html lang="en" data-accent="mono" data-theme="THEME">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <style>
    ${fs.readFileSync(BASE_CSS, "utf8")}
    body { margin: 0; font-family: var(--font-body); background: #e8e8ec; }
    .stack { display: flex; flex-direction: column; gap: 0; width: 360px; }
    .bar { display: flex; align-items: center; justify-content: space-between; padding: 12px 16px; min-height: 56px; }
    .bar span { font-weight: 600; font-size: 15px; }
    .bottom { margin-top: 12px; }
    .nav { display: flex; justify-content: space-around; padding: 8px 0 12px; min-height: 56px; }
    .nav a { font-size: 11px; color: var(--chrome-fg-muted); text-decoration: none; display: flex; flex-direction: column; align-items: center; gap: 4px; }
    .nav a.active { color: var(--chrome-cta); font-weight: 700; }
    .sidebar { margin-top: 12px; padding: 16px; border-radius: 12px; max-width: 280px; }
    .cta { margin-top: 12px; display: inline-flex; min-height: 44px; align-items: center; justify-content: center; width: 100%; border-radius: 12px; font-weight: 600; border: 0; }
  </style>
</head>
<body>
  <div class="stack">
    <header class="${headerClass} bar"><span>Shop header</span><span>Cart</span></header>
    <nav class="${bottomClass} bottom nav">
      <a class="active" href="#">Home</a><a href="#">Browse</a><a href="#">Ask</a><a href="#">Orders</a><a href="#">Account</a>
    </nav>
    <aside class="${sidebarClass} sidebar">
      <strong style="color:var(--text)">Filters</strong>
      <button type="button" class="v-chrome-cta cta" style="${ctaStyle}">Apply filters</button>
    </aside>
  </div>
</body>
</html>`;

fs.mkdirSync(OUT_DIR, { recursive: true });

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 360, height: 640 });
for (const theme of ["light", "dark"]) {
  await page.setContent(html.replaceAll("THEME", theme), { waitUntil: "load" });
  await page.screenshot({
    path: path.join(OUT_DIR, `${LABEL}-${theme}-360.png`),
    fullPage: true,
  });
}
await browser.close();
console.log(`Wrote 360px screenshots to ${OUT_DIR}`);