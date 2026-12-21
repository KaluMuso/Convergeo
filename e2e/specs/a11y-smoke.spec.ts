import AxeBuilder from "@axe-core/playwright";
import type { Page as AxePage, Page } from "playwright-core";

import { path } from "../fixtures/env";
import { expect, test } from "../fixtures/test-base";

/** Cart keeps auth/session channels open in CI; wait for cart UI instead of networkidle. */
async function waitForAxeRouteReady(page: Page, route: string) {
  await page.waitForLoadState("domcontentloaded");
  if (route === "/cart") {
    await page.getByTestId("cart-page-header").waitFor({ state: "visible" });
    await Promise.race([
      page.getByTestId("cart-page").waitFor({ state: "visible", timeout: 30_000 }),
      page.getByTestId("cart-empty-panel").waitFor({ state: "visible", timeout: 30_000 }),
      page.getByTestId("cart-load-error").waitFor({ state: "visible", timeout: 30_000 }),
    ]);
    return;
  }
  // /checkout with an empty cart client-redirects to /cart once the cart loads;
  // let navigation settle so axe never runs in a context that is being torn down.
  await page.waitForLoadState("networkidle");
  let settledUrl = "";
  while (settledUrl !== page.url()) {
    settledUrl = page.url();
    await page.waitForTimeout(500);
  }
  await page.waitForLoadState("load");
}

/**
 * Cheap axe smoke for customer chrome (H10). Serious a11y regressions fail CI;
 * advisory rules can be tightened once staging content is stable.
 */
test.describe("a11y-smoke", () => {
  for (const route of ["/", "/search?q=laptop", "/cart", "/checkout"] as const) {
    test(`axe critical/serious on ${route}`, async ({ page }, testInfo) => {
      const expectedViewport = testInfo.project.metadata.perfA11yViewport;
      if (expectedViewport) expect(page.viewportSize()).toEqual(expectedViewport);
      await page.goto(path(route));
      await waitForAxeRouteReady(page, route);

      // axe-core pins playwright-core Page; @playwright/test Page is structurally compatible.
      const results = await new AxeBuilder({ page: page as unknown as AxePage })
        .withTags(["wcag2a", "wcag2aa"])
        .analyze();

      const blockers = results.violations.filter(
        (violation) => violation.impact === "critical" || violation.impact === "serious",
      );

      expect(blockers, blockers.map((v) => `${v.id}: ${v.help}`).join("\n")).toEqual([]);
    });
  }
});
