/** One-off 360px glass evidence shots — light/dark home + shop chrome. */
import puppeteer from "puppeteer";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const outDir = process.argv[2] ?? "/opt/cursor/artifacts/glass-360px/before";
const baseUrl = process.argv[3] ?? "http://127.0.0.1:3000";

async function shot(page, file, theme) {
  await page.setViewport({ width: 360, height: 800, deviceScaleFactor: 2 });
  await page.goto(`${baseUrl}/en`, { waitUntil: "networkidle2", timeout: 120_000 });
  await page.evaluate((t) => {
    document.documentElement.dataset.theme = t;
    try {
      window.localStorage.setItem("vergeo5-theme", t);
    } catch {
      /* ignore */
    }
  }, theme);
  await new Promise((r) => setTimeout(r, 400));
  const target = path.join(outDir, file);
  await page.screenshot({ path: target, fullPage: false });
  console.log("wrote", target);
}

const browser = await puppeteer.launch({
  headless: true,
  args: ["--no-sandbox", "--disable-setuid-sandbox"],
});
const page = await browser.newPage();
await mkdir(outDir, { recursive: true });
await shot(page, "home-light-360.png", "light");
await shot(page, "home-dark-360.png", "dark");
await browser.close();