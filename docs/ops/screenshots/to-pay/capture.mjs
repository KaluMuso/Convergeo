import puppeteer from "puppeteer";
import { fileURLToPath } from "node:url";
import path from "node:path";

const dir = path.dirname(fileURLToPath(import.meta.url));

const shots = [
  { file: "before-orders-360-light.html", out: "before-orders-360-light.webp" },
  { file: "before-orders-360-dark.html", out: "before-orders-360-dark.webp" },
  { file: "after-to-pay-360-light.html", out: "after-to-pay-360-light.webp" },
  { file: "after-to-pay-360-dark.html", out: "after-to-pay-360-dark.webp" },
];

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
for (const shot of shots) {
  const page = await browser.newPage();
  await page.setViewport({ width: 360, height: 780, deviceScaleFactor: 2 });
  await page.goto(`file://${path.join(dir, shot.file)}`, { waitUntil: "networkidle0" });
  await page.screenshot({
    path: path.join(dir, shot.out),
    type: "webp",
    fullPage: true,
  });
  await page.close();
}
await browser.close();