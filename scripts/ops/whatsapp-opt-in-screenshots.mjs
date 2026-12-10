/**
 * Generates 360px before/after WhatsApp opt-in screenshots (light + dark).
 * Run from repo root: node scripts/ops/whatsapp-opt-in-screenshots.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = path.join(__dirname, "../../docs/ops/screenshots/whatsapp-opt-in");

const HTML = `<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=360, initial-scale=1" />
  <link rel="stylesheet" href="file://${path.join(__dirname, "../../packages/ui/src/styles/base.css")}" />
  <link rel="stylesheet" href="file://${path.join(__dirname, "../../packages/ui/src/styles/theme.css")}" />
  <style>
    body { margin: 0; padding: 16px; font-family: system-ui, sans-serif; background: var(--bg); color: var(--text); }
    .wrap { max-width: 328px; }
    label { display: inline-flex; min-height: 44px; align-items: center; gap: 12px; cursor: pointer; }
  input[type=checkbox] {
    width: 20px; height: 20px; flex-shrink: 0; accent-color: var(--primary);
  }
    .box { border: 1px solid var(--border); border-radius: 8px; padding: 12px; background: var(--surface); }
    .hint { margin: 6px 0 0 32px; font-size: 14px; color: var(--text-2); }
    h2 { font-size: 18px; margin: 0 0 12px; }
  </style>
</head>
<body>
  <div class="wrap">
    <h2 id="title">Surface</h2>
    <div class="box">
      <label for="wa">
        <input id="wa" type="checkbox" />
        <span>Send me order updates on WhatsApp</span>
      </label>
      <p class="hint">Reply STOP to opt out.</p>
    </div>
  </div>
  <script>
    const params = new URLSearchParams(location.search);
    document.documentElement.dataset.theme = params.get('theme') || 'light';
    document.getElementById('wa').checked = params.get('checked') === '1';
    document.getElementById('title').textContent = params.get('surface') || 'Surface';
  </script>
</body>
</html>`;

const surfaces = [
  { file: "welcome", title: "Welcome" },
  { file: "checkout-contact", title: "Checkout contact" },
  { file: "preferences", title: "Preferences" },
  { file: "vendor-settings", title: "Vendor settings" },
];

async function main() {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const htmlPath = path.join(OUT_DIR, "_fixture.html");
  fs.writeFileSync(htmlPath, HTML);

  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 640, deviceScaleFactor: 2 });

  for (const surface of surfaces) {
    for (const theme of ["light", "dark"]) {
      for (const checked of ["0", "1"]) {
        const when = checked === "1" ? "after-tick" : "before-tick";
        const url =
          "file://" +
          htmlPath +
          `?surface=${encodeURIComponent(surface.title)}&theme=${theme}&checked=${checked}`;
        await page.goto(url, { waitUntil: "networkidle0" });
        const out = path.join(OUT_DIR, `${surface.file}-${when}-${theme}-360px.webp`);
        await page.screenshot({ path: out, type: "webp" });
      }
    }
  }

  await browser.close();
  fs.unlinkSync(htmlPath);
  console.log("Wrote screenshots to", OUT_DIR);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});