// 360px light/dark WebP clips of the PDP sticky bar on the fixture-backed PDP route.
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

import { startMockBackend } from "../harness/mock-backend.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, process.argv[2] === "after" ? "after" : "before");
const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const PDP = "/en/p/hp-250-g9-core-i5";

async function main() {
  let mock = null;
  if (process.env.SKIP_MOCK !== "1") {
    mock = await startMockBackend({ port: 54331 });
  }
  await mkdir(OUT, { recursive: true });

  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });

  try {
    for (const theme of ["light", "dark"]) {
      const page = await browser.newPage();
      await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2, isMobile: true });
      await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: theme }]);

      await page.goto(`${BASE}${PDP}`, { waitUntil: "networkidle2", timeout: 120_000 });
      await page.evaluate(() => {
        document.documentElement.dataset.theme =
          window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
        window.scrollTo(0, document.body.scrollHeight);
      });
      await page.waitForSelector('[data-testid="pdp-sticky-mobile-atc"]', { timeout: 60_000 });

      const bar = await page.$('[data-testid="pdp-sticky-mobile-atc"]');
      if (!bar) throw new Error("sticky bar not found");
      const box = await bar.boundingBox();
      if (!box) throw new Error("sticky bar has no layout box");

      const clip = {
        x: 0,
        y: Math.max(0, box.y - 8),
        width: 360,
        height: Math.min(780 - Math.max(0, box.y - 8), box.height + 16),
      };
      const data = await page.screenshot({ type: "webp", quality: 72, clip });
      await writeFile(join(OUT, `sticky-bar-360-${theme}.webp`), data);
      await page.close();
    }
  } finally {
    await browser.close();
    await mock?.close();
  }

  console.log(`Wrote 360 light/dark sticky bar shots to ${OUT}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});