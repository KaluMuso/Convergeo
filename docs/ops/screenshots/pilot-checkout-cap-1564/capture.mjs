import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import puppeteer from "puppeteer";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MOCK = path.join(__dirname, "mock-cart-summary.html");

async function encodeWebp(page) {
  for (const quality of [72, 62, 52, 44, 36, 30]) {
    const data = await page.screenshot({ type: "webp", quality, captureBeyondViewport: false });
    if (data.length <= 80_000) return data;
  }
  throw new Error("screenshot over 80KB budget");
}

async function main() {
  const browser = await puppeteer.launch({
    headless: true,
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
  await mkdir(__dirname, { recursive: true });

  for (const variant of ["before", "after"]) {
    for (const theme of ["light", "dark"]) {
      const url = `file://${MOCK}?variant=${variant}&theme=${theme}`;
      await page.goto(url, { waitUntil: "networkidle0" });
      const bytes = await encodeWebp(page);
      const name = `${variant}-${theme}-360.webp`;
      await writeFile(path.join(__dirname, name), bytes);
      console.log(`wrote ${name} (${bytes.length} bytes)`);
    }
  }

  await browser.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});