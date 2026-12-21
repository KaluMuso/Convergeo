// Quick horizontal-overflow audit at 360px for visual pass routes.
import { startMockBackend } from "../harness/mock-backend.mjs";
import puppeteer from "puppeteer";

const ROUTES = [
  { name: "checkout", base: "http://127.0.0.1:3000", path: "/en/checkout", port: 54331, roles: ["customer"], signedIn: true },
  { name: "pdp", base: "http://127.0.0.1:3000", path: "/en/p/hp-250-g9-core-i5", port: 54331, roles: ["customer"], signedIn: false },
  { name: "vendor-home", base: "http://127.0.0.1:3001", path: "/en", port: 54332, roles: ["customer", "vendor"], signedIn: true },
];

const auditOverflow = () => `
  (() => {
    const vw = document.documentElement.clientWidth;
  const offenders = [];
    const nodes = document.querySelectorAll("body *");
    for (const el of nodes) {
      const rect = el.getBoundingClientRect();
      if (rect.width < 8 || rect.height < 8) continue;
      const style = getComputedStyle(el);
      if (style.visibility === "hidden" || style.display === "none") continue;
      const overflowX = rect.right - vw;
      if (overflowX > 2) {
        const testId = el.getAttribute("data-testid");
        offenders.push({
          tag: el.tagName.toLowerCase(),
          testId,
          className: (el.className || "").toString().slice(0, 80),
          overflowPx: Math.round(overflowX * 10) / 10,
          text: (el.textContent || "").trim().slice(0, 60),
        });
      }
    }
    offenders.sort((a, b) => b.overflowPx - a.overflowPx);
    return { vw, count: offenders.length, top: offenders.slice(0, 12) };
  })()
`;

async function main() {
  const browser = await puppeteer.launch({ headless: true, args: ["--no-sandbox"] });
  for (const route of ROUTES) {
    const backend = await startMockBackend({ port: route.port });
    backend.setRoles(route.roles);
    const page = await browser.newPage();
    await page.setViewport({ width: 360, height: 780, isMobile: true, hasTouch: true });
    if (route.signedIn) {
      const cookie = backend.sessionCookie();
      await page.setCookie({ ...cookie, url: route.base, sameSite: "Lax" });
    }
    await page.goto(`${route.base}${route.path}`, { waitUntil: "networkidle0", timeout: 120_000 });
    await new Promise((r) => setTimeout(r, 2000));
    const result = await page.evaluate(auditOverflow());
    console.log(JSON.stringify({ route: route.name, path: route.path, ...result }, null, 2));
    if (backend.unhandled.size) {
      console.log("unfixtured:", [...backend.unhandled.keys()].slice(0, 8));
    }
    await backend.close();
    await page.close();
  }
  await browser.close();
}

await main();