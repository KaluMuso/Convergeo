import fs from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer";

const BASE = "http://127.0.0.1:3000";
const OUT = path.dirname(new URL(import.meta.url).pathname);
const routes = [
  { name: "home", path: "/en" },
  { name: "services", path: "/en/services" },
  { name: "events", path: "/en/events" },
];

const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });

for (const route of routes) {
  for (const theme of ["light", "dark"]) {
    const page = await browser.newPage();
    await page.setViewport({ width: 360, height: 900, deviceScaleFactor: 2, isMobile: true });
    await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: theme }]);
    await page.goto(`${BASE}${route.path}`, { waitUntil: "networkidle2", timeout: 60_000 });
    await page.evaluate((mode) => {
      document.documentElement.dataset.theme = mode;
      document.documentElement.classList.toggle("dark", mode === "dark");
    }, theme);
    await new Promise((r) => setTimeout(r, 400));
    const file = path.join(OUT, `${route.name}-360-${theme}.webp`);
    await page.screenshot({ path: file, type: "webp", quality: 82, fullPage: true });
    await page.close();
    console.log("wrote", file);
  }
}

await browser.close();