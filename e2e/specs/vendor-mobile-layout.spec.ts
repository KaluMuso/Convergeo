import { startMockBackend } from "../../docs/ops/screenshots/harness/mock-backend.mjs";
import { MIN_TOUCH_TARGET_PX } from "../fixtures/viewports";

import { expect, test } from "@playwright/test";

const VENDOR_BASE = process.env.E2E_VENDOR_BASE_URL ?? "http://127.0.0.1:3001";
const MOCK_PORT = Number(process.env.VENDOR_LAYOUT_MOCK_PORT ?? "54339");

const ROUTES = [
  { path: "/en", name: "home" },
  { path: "/en/orders", name: "orders" },
  { path: "/en/listings", name: "listings" },
  { path: "/en/events/new", name: "events-new" },
  { path: "/en/jobs", name: "jobs" },
] as const;

test.describe("vendor · mobile layout @360", () => {
  test.describe.configure({ mode: "serial" });

  test.use({
    viewport: { width: 360, height: 800 },
    baseURL: VENDOR_BASE,
  });

  let mock: Awaited<ReturnType<typeof startMockBackend>> | undefined;

  test.beforeAll(async () => {
    const externalSession = process.env.VENDOR_FIXTURE_SESSION?.trim();
    if (externalSession) {
      mock = {
        setRoles: () => undefined,
        close: async () => undefined,
        sessionCookie: () => ({ name: "sb-127-auth-token", value: externalSession }),
      };
      return;
    }
    try {
      mock = await startMockBackend({ port: MOCK_PORT });
      mock.setRoles(["vendor"]);
    } catch (error: unknown) {
      const code = (error as NodeJS.ErrnoException)?.code;
      if (code === "EADDRINUSE") {
        throw new Error(
          `Port ${MOCK_PORT} is already bound — stop the other harness or set VENDOR_FIXTURE_SESSION (see docs/ops/lighthouse-vendor-layout-360.md)`,
        );
      }
      throw error;
    }
  });

  test.afterAll(async () => {
    await mock?.close();
  });

  for (const route of ROUTES) {
    test(`no horizontal overflow on ${route.name}`, async ({ page, context }) => {
      test.skip(!mock, "mock backend unavailable");
      let vendorUp = false;
      try {
        const probe = await fetch(`${VENDOR_BASE}/en/health`);
        vendorUp = probe.ok;
      } catch {
        vendorUp = false;
      }
      test.skip(!vendorUp, `vendor app not reachable at ${VENDOR_BASE} (use harness env)`);

      const cookie = mock!.sessionCookie();
      await context.addCookies([{ name: cookie.name, value: cookie.value, url: VENDOR_BASE }]);

      const response = await page.goto(route.path, {
        waitUntil: "domcontentloaded",
        timeout: 60_000,
      });
      expect(response?.status(), `${route.path} status`).toBeLessThan(400);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
      );
      expect(overflow, `horizontal overflow on ${route.path}`).toBe(false);
    });
  }

  test("shell header controls meet minimum touch height", async ({ page, context }) => {
    test.skip(!mock, "mock backend unavailable");
    let vendorUp = false;
    try {
      const probe = await fetch(`${VENDOR_BASE}/en/health`);
      vendorUp = probe.ok;
    } catch {
      vendorUp = false;
    }
    test.skip(!vendorUp, `vendor app not reachable at ${VENDOR_BASE} (use harness env)`);

    const cookie = mock!.sessionCookie();
    await context.addCookies([{ name: cookie.name, value: cookie.value, url: VENDOR_BASE }]);
    await page.goto("/en/listings", { waitUntil: "domcontentloaded", timeout: 60_000 });

    const bell = page.getByTestId("notification-bell");
    await expect(bell).toBeVisible();
    const box = await bell.boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(MIN_TOUCH_TARGET_PX);

    const bottomNav = page.getByRole("navigation", { name: /vendor navigation/i });
    const firstTab = bottomNav.getByRole("link").first();
    await expect(firstTab).toBeVisible();
    const tabBox = await firstTab.boundingBox();
    expect(tabBox?.height ?? 0).toBeGreaterThanOrEqual(MIN_TOUCH_TARGET_PX);
  });
});
