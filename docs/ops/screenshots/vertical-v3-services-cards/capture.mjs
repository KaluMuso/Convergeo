/**
 * 360px light + dark WebP of the services card demo.
 * Before = classic solid cards. After = glass cards + ink header.
 *
 * Requires customer dev on :3000 with:
 *   NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
 *   NEXT_PUBLIC_ENABLE_VERTICAL_SHELL_DEMO=true
 */
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const OUT_DIR = __dirname;
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";

const SHOTS = [
  { name: "browse-360", query: "surface=before&view=browse&shell=1&live=1&shot=1", phase: "before" },
  { name: "browse-360", query: "surface=after&view=browse&shell=1&live=1&shot=1", phase: "after" },
  { name: "detail-360", query: "surface=before&view=detail&shell=1&live=1&id=braids&shot=1", phase: "before" },
  { name: "detail-360", query: "surface=after&view=detail&shell=1&live=1&id=braids&shot=1", phase: "after" },
  {
    name: "detail-360",
    query: "surface=after&view=detail&shell=1&live=0&id=braids&shot=1",
    phase: "coming-soon",
  },
];

async function capture() {
  await mkdir(OUT_DIR, { recursive: true });
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 800, deviceScaleFactor: 2 });

  for (const scheme of ["light", "dark"]) {
    await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
    for (const shot of SHOTS) {
      const url = `${BASE}/en/ui/vertical-services?${shot.query}`;
      await page.goto(url, { waitUntil: "networkidle0", timeout: 120_000 });
      await page.waitForSelector('[data-testid="vertical-shell"]', { timeout: 30_000 });
      await page.evaluate((theme) => {
        document.documentElement.dataset.theme = theme;
        document
          .querySelectorAll(
            "[data-testid='floating-actions'], footer, nextjs-portal, [data-nextjs-toast], [data-nextjs-dialog-overlay]",
          )
          .forEach((node) => {
            node.remove();
          });
      }, scheme);
      const out = path.join(OUT_DIR, `${shot.name}-${scheme}-${shot.phase}.webp`);
      await page.screenshot({ path: out, type: "webp" });
      console.log(`wrote ${out}`);
    }
  }

  await browser.close();
}

capture().catch((error) => {
  console.error(error);
  process.exit(1);
});
