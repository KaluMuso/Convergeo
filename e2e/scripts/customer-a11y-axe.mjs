// Local axe sweep for customer a11y pass (loopback dev + fixture API).
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "playwright";

import { startMockBackend } from "../../docs/ops/screenshots/harness/mock-backend.mjs";

const BASE = process.env.CUSTOMER_URL ?? "http://127.0.0.1:3000";
const MOCK_PORT = Number(process.env.MOCK_PORT ?? "54331");

const ROUTES = [
  { name: "home", path: "/en", signedIn: false },
  { name: "search", path: "/en/search?q=laptop", signedIn: false },
  { name: "pdp", path: "/en/p/hp-250-g9-core-i5", signedIn: false },
  { name: "cart", path: "/en/cart", signedIn: true },
];

async function main() {
  const mock = await startMockBackend({ port: MOCK_PORT });
  mock.setRoles(["customer"]);

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 360, height: 780 } });

  for (const route of ROUTES) {
    if (route.signedIn) {
      const cookie = mock.sessionCookie();
      await context.addCookies([{ name: cookie.name, value: cookie.value, url: BASE }]);
    }
    const page = await context.newPage();
    const theme = process.env.AXE_THEME ?? "light";
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(`${BASE}${route.path}`, { waitUntil: "networkidle", timeout: 120_000 });
    await page.waitForTimeout(1500);

    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    const blockers = results.violations.filter(
      (v) => v.impact === "critical" || v.impact === "serious",
    );
    const moderate = results.violations.filter((v) => v.impact === "moderate");

    console.log(`\n=== ${route.name} (${route.path}) ===`);
    console.log(`title: ${await page.title()}`);
    if (blockers.length === 0) {
      console.log("no critical/serious violations");
    } else {
      for (const v of blockers) {
        console.log(`- ${v.id} (${v.impact}): ${v.help} — ${v.nodes.length} node(s)`);
        for (const node of v.nodes.slice(0, 2)) {
          console.log(`    ${node.html.slice(0, 140)}`);
        }
      }
    }
    if (moderate.length > 0) {
      console.log(`moderate: ${moderate.map((v) => v.id).join(", ")}`);
    }

    await page.close();
    if (route.signedIn) {
      await context.clearCookies();
    }
  }

  await browser.close();
  await mock.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});