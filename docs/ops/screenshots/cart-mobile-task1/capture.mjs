// 360px light/dark WebP clips for TASK 1 cart + mini-cart UI (layout mocks).
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const HERE = dirname(fileURLToPath(import.meta.url));
const phase = process.argv[2] === "before" ? "before" : "after";

async function encode(page) {
  for (const quality of [72, 62, 52, 44, 36]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 120_000) return data;
  }
  return page.screenshot({ type: "webp", quality: 30, captureBeyondViewport: false });
}

async function main() {
  const outDir = join(HERE, phase);
  await mkdir(outDir, { recursive: true });
  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });

  try {
    for (const theme of ["light", "dark"]) {
      for (const scene of ["cart", "minicart", "pdp-adding"]) {
        const page = await browser.newPage();
        await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2, isMobile: true });
        const url = `file://${join(HERE, `mock-${scene}.html`)}?phase=${phase}&theme=${theme}`;
        await page.goto(url, { waitUntil: "networkidle0" });
        const bytes = await encode(page);
        await writeFile(join(outDir, `${scene}-360-${theme}.webp`), bytes);
        await page.close();
      }
    }
    console.log(`Wrote ${phase} 360px clips to ${outDir}`);
  } finally {
    await browser.close();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});