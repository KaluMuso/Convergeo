import { chromium } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const fixture = join(here, "../../docs/designs/glass/pr-1304-vendor-coupons/fixture.html");
const out = join(here, "../../docs/designs/glass/pr-1304-vendor-coupons");

const combos = [
  ["before", "light", "before-light-360.png"],
  ["before", "dark", "before-dark-360.png"],
  ["after", "light", "after-light-360.png"],
  ["after", "dark", "after-dark-360.png"],
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
for (const [variant, theme, file] of combos) {
  await page.goto(`file://${fixture}?variant=${variant}&theme=${theme}`);
  await page.waitForTimeout(200);
  await page.locator("#capture").screenshot({ path: join(out, file) });
}
await browser.close();