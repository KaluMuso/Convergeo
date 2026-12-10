#!/usr/bin/env node
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const OUT = join(
  import.meta.dirname,
  "../../docs/ops/screenshots/vendor-signin-validation-timing/images",
);
const baseUrl = process.env.VENDOR_URL ?? "http://127.0.0.1:3001";
const label = process.env.SCREENSHOT_LABEL ?? "after";

async function shot(page, name) {
  await page.screenshot({ path: join(OUT, name), fullPage: true });
}

async function captureVariant(browser, theme, prefix) {
  const context = await browser.newContext({
    viewport: { width: 360, height: 800 },
    colorScheme: theme,
  });
  const page = await context.newPage();
  await page.addInitScript((mode) => {
    localStorage.setItem("vg-theme", mode);
    document.documentElement.dataset.theme = mode;
  }, theme);
  for (const path of ["/en/login", "/en/signup"]) {
    const short = path.includes("login") ? "login" : "signup";
    await page.goto(`${baseUrl}${path}`, { waitUntil: "networkidle" });
    await shot(page, `${prefix}-${short}-360.png`);
  }
  await context.close();
}

const browser = await chromium.launch();
await mkdir(OUT, { recursive: true });
await captureVariant(browser, "light", label);
await captureVariant(browser, "dark", `${label}-dark`);
await browser.close();
console.log("Saved screenshots to", OUT);