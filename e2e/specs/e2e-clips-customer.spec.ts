import { BASE_URL, flag, path, VENDOR_BASE_URL } from "../fixtures/env";
import { resolveGate } from "../fixtures/gating";
import {
  CLIPS_CUSTOMER_FLAG,
  clipsCustomerEntryPaths,
  installClipsCustomerFlagMock,
  installClipsFeedMock,
  installVendorClipSubmitMock,
} from "../fixtures/clips-customer-mock";
import { installMockBuyerSession } from "../fixtures/payment-fixtures";
import { expect, test } from "../fixtures/test-base";

test.use({ serviceWorkers: "block", viewport: { width: 360, height: 800 } });

/**
 * Customer Clips (`clips_customer` / `clips` flag): entry points, pilot eligibility,
 * and vendor submit → pending_review (API mocked).
 */
test.describe("e2e · clips customer", () => {
  const clipsSsrReady = () => flag("E2E_CLIPS");

  test("clips_customer OFF hides Clips entry points", async ({ page }) => {
    await installClipsCustomerFlagMock(page, false);
    await installMockBuyerSession(page);
    await page.goto(path("/"));
    await expect(page.getByRole("link", { name: /^clips$/i })).toHaveCount(0);
    await expect(page.getByRole("link", { name: /short product videos/i })).toHaveCount(0);

    await page.goto(clipsCustomerEntryPaths().feed);
    await expect(page.getByTestId("clips-scroller")).toHaveCount(0);
    await expect(page.getByTestId("clips-empty")).toHaveCount(0);
    const notFound = page
      .getByRole("heading", { name: /page not found|not found/i })
      .or(page.getByTestId("pdp-unavailable"));
    await expect(notFound.first()).toBeVisible({ timeout: 15_000 });
  });

  test("clips_customer ON shows feed; pilot ineligible → empty state", async ({ page }) => {
    if (!clipsSsrReady()) {
      const gate = resolveGate({
        kind: "FEATURE_DISABLED",
        journey: "clips customer feed (SSR flag)",
        fixtures: ["E2E_CLIPS"],
      });
      test.info().annotations.push({ type: "skip-reason", description: gate.reason });
      test.skip(true, gate.reason);
      return;
    }

    await installClipsCustomerFlagMock(page, true);
    await installClipsFeedMock(page, { pilotEligible: false });
    await installMockBuyerSession(page);

    await page.goto(clipsCustomerEntryPaths().feed);
    await expect(page.getByTestId("clips-empty")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("clip-shop-trigger")).toHaveCount(0);
    test.info().annotations.push({
      type: "clips_customer",
      description: `${CLIPS_CUSTOMER_FLAG}=on, pilotEligible=false → empty feed`,
    });
  });

  test("clips_customer ON + eligible clip surfaces shop entry", async ({ page }) => {
    if (!clipsSsrReady()) {
      test.skip(true, "E2E_CLIPS=1 required for SSR /clips route");
      return;
    }

    await installClipsCustomerFlagMock(page, true);
    await installClipsFeedMock(page, { pilotEligible: true });
    await installMockBuyerSession(page);

    await page.goto(clipsCustomerEntryPaths().feed);
    await expect(page.getByTestId("clips-scroller")).toBeVisible({ timeout: 30_000 });
    const trigger = page.getByTestId("clip-shop-trigger").first();
    await expect(trigger).toBeVisible();
    await trigger.click();
    await expect(page.getByTestId("clip-product-sheet")).toBeVisible();
  });

  test("vendor submit shows pending_review (mocked API)", async ({ page }) => {
    if (VENDOR_BASE_URL.replace(/\/$/, "") === BASE_URL.replace(/\/$/, "")) {
      test.skip(true, "E2E_VENDOR_BASE_URL must point at the vendor app");
      return;
    }

    const submits = await installVendorClipSubmitMock(page);
    await installClipsCustomerFlagMock(page, true);
    await installMockBuyerSession(page);

    await page.goto(`${VENDOR_BASE_URL.replace(/\/$/, "")}/en/clips`);
    const studioLink = page.getByRole("link", { name: /new clip|create/i });
    if ((await studioLink.count()) === 0) {
      test.skip(true, "vendor clips route not reachable without clips SSR flag + vendor session");
      return;
    }

    await studioLink.first().click();
    await page.getByTestId("clips-submit").click();
    await expect.poll(() => submits.submits).toBeGreaterThan(0);
    await expect(page.getByText(/pending|awaiting review|review/i).first()).toBeVisible({
      timeout: 15_000,
    });
  });
});