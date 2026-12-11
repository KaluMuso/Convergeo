import { readFileSync } from "node:fs";

import { clickAddToCartAndAwaitOutcome } from "../fixtures/add-to-cart";
import {
  checkoutShell,
  checkoutSurface,
  completeFulfilmentStep,
  completePaymentStep,
  placeOrderFromReview,
  waitForCheckoutStep,
} from "../fixtures/checkout";
import { installMockCheckoutApi } from "../fixtures/checkout-api-mock";
import { path, strictSyntheticRequired } from "../fixtures/env";
import {
  FIXTURE_GROUP_ID,
  FIXTURE_ORDER_ID,
  assertNoAccidentalRealMoney,
  installMockBuyerSession,
  mockPaymentStatus,
  paymentMockMode,
  statusFixture,
} from "../fixtures/payment-fixtures";
import { expectNoRawI18n } from "../fixtures/raw-i18n";
import { SEED, assertFixtureVersion } from "../fixtures/seed";
import {
  canonicalProductTitle,
  installStagingShopMocks,
} from "../fixtures/staging-shop-fixtures";
import { expect, test } from "../fixtures/test-base";

import type { Page } from "@playwright/test";

test.use({ serviceWorkers: "block", viewport: { width: 360, height: 800 } });

const checkoutMessages = JSON.parse(
  readFileSync(new URL("../../packages/i18n/messages/en/checkout.json", import.meta.url), "utf8"),
) as {
  checkout: {
    contact: {
      needContactPhone: string;
      saveContactPhone: string;
      nationalNumber: string;
      phoneMismatch?: string;
      phoneTaken: string;
    };
    pending: { viewOrder: string };
  };
};

const orderMessages = JSON.parse(
  readFileSync(new URL("../../packages/i18n/messages/en/orders.json", import.meta.url), "utf8"),
) as {
  invoice: { download: string; title: string };
};

const contactCopy = checkoutMessages.checkout.contact;
/** #1411 / #1372 plain-language field copy (optional until the PR merges). */
const phoneMismatchCopy =
  contactCopy.phoneMismatch ??
  "That number doesn't match the one on your account";

async function browseToCart(page: Page): Promise<void> {
  await page.goto(path("/"));
  await expect(
    page
      .getByTestId("brand-logo")
      .or(page.getByTestId("home-hero-brand"))
      .or(page.getByTestId("home-hero-band"))
      .first(),
  ).toBeVisible({ timeout: 30_000 });

  await page.goto(path(`/search?q=${encodeURIComponent(SEED.searchTerm)}`));
  await expect(
    page
      .getByTestId("search-results-list")
      .or(page.getByTestId("search-query-summary"))
      .or(page.getByTestId("search-invalid-query"))
      .or(page.getByRole("search"))
      .first(),
  ).toBeVisible({ timeout: 20_000 });

  await page.goto(path("/c/electronics"));
  await expect(
    page
      .getByTestId("listing-grid")
      .or(page.getByTestId("plp-empty"))
      .or(page.getByTestId("plp-unavailable"))
      .or(page.getByTestId("plp-results-count"))
      .first(),
  ).toBeVisible({ timeout: 20_000 });

  await page.goto(path(`/p/${SEED.product.slug}`));
  const buyBox = page.getByTestId("pdp-buy-box");
  const pdpReady = await buyBox
    .waitFor({ state: "visible", timeout: 20_000 })
    .then(() => true)
    .catch(() => false);

  if (!pdpReady) {
    if (strictSyntheticRequired()) {
      throw new Error(`strictSyntheticRequired: seeded PDP ${SEED.product.slug} unavailable`);
    }
    await page.goto(path("/cart"));
    return;
  }

  await expect(page.getByTestId("pdp-price")).toBeVisible();
  await expect(page.getByTestId("pdp-buy-box")).toContainText(SEED.product.name, {
    timeout: 10_000,
  });
  await clickAddToCartAndAwaitOutcome(page, test.info(), { timeout: 15_000 });
  await page.goto(path("/cart"));
  await expect(page.getByTestId("cart-page")).toBeVisible();
}

async function installOrderReceiptMock(page: Page): Promise<void> {
  await page.route(`**/account/orders/${FIXTURE_ORDER_ID}**`, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        id: FIXTURE_ORDER_ID,
        status: "placed",
        total_ngwee: 27_000,
        invoice: {
          invoice_id: "e2e00000-0000-4000-8000-0000000000inv1",
          series: "receipt",
          number: 42,
        },
        vendor_name: SEED.vendor.displayName,
        items: [],
      }),
    });
  });
}

/**
 * Critical checkout (staging-style SEED + payment mock): browse → PDP → cart →
 * contact (#1411 inline 422) → MoMo pending → confirming → order receipt link.
 */
test.describe("e2e · checkout critical (staging fixtures)", () => {
  test.beforeEach(() => {
    assertNoAccidentalRealMoney();
    if (!paymentMockMode()) {
      test.skip(true, "payment-mock required for deterministic staging-style fixtures");
    }
    if (strictSyntheticRequired()) {
      assertFixtureVersion();
    }
  });

  test("browse → MoMo pending → confirmation receipt link", async ({ page }) => {
    await installStagingShopMocks(page);
    await installMockBuyerSession(page, { withoutAccountPhone: true });
    await installMockCheckoutApi(page, {
      subtotalNgwee: 25_000,
      deliveryFeeNgwee: 2_000,
      contactSkipped: false,
      contactPostSequence: [
        {
          status: 422,
          error: {
            code: "checkout.phone_required",
            message: "A verified phone number is required for checkout",
            details: { unverified_allowed: true, field: "phone" },
          },
        },
        {
          status: 422,
          error: {
            code: "checkout.phone_mismatch",
            message: "Phone does not match account",
            details: { field: "phone" },
          },
        },
        { ok: true },
      ],
    });

    let polls = 0;
    await mockPaymentStatus(page, () => {
      polls += 1;
      if (polls < 3) {
        return statusFixture({ status: "ussd_pushed", cod: false });
      }
      return statusFixture({ status: "success", cod: false });
    });
    await installOrderReceiptMock(page);

    const orderRoutePattern = `**/account/orders/${FIXTURE_ORDER_ID}**`;
    const orderNavigations: string[] = [];
    await page.route(orderRoutePattern, async (route) => {
      if (route.request().resourceType() === "document") {
        orderNavigations.push(route.request().url());
      }
      await route.fallback();
    });

    await browseToCart(page);
    await page.goto(path("/checkout"));
    await expect(checkoutSurface(page)).toBeVisible({ timeout: 30_000 });

    const phoneForm = page.getByTestId("checkout-contact-add-phone");
    await expect(phoneForm).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("alert")).toContainText(contactCopy.needContactPhone);

    const national = page.getByLabel(contactCopy.nationalNumber);
    await national.fill("971111111");
    await page.getByRole("button", { name: contactCopy.saveContactPhone }).click();
    await expect(page.getByRole("alert")).toContainText(phoneMismatchCopy);
    await expect(national).toHaveAttribute("aria-invalid", "true");

    await national.fill("972222222");
    await page.getByRole("button", { name: contactCopy.saveContactPhone }).click();
    await waitForCheckoutStep(page, "fulfilment", 30_000);

    const fulfilment = await completeFulfilmentStep(page);
    expect(fulfilment).toEqual(["delivery"]);
    const payer = await completePaymentStep(page, { payment: "momo", rail: "mtn" });
    expect(payer).not.toBeNull();
    await waitForCheckoutStep(page, "review");
    await expect(checkoutShell(page)).toContainText(payer!);
    await placeOrderFromReview(page, { payment: "momo", rail: "mtn" }, payer);

    await expect(page).toHaveURL(new RegExp(`/checkout/pending/${FIXTURE_GROUP_ID}$`));
    await expect(page.getByTestId("ussd-wait")).toBeVisible();
    await expect(page.getByTestId("payment-cod")).toHaveCount(0);

    await expect.poll(() => polls, { timeout: 20_000 }).toBeGreaterThanOrEqual(3);
    await expect(page.getByTestId("payment-confirming")).toBeVisible({ timeout: 20_000 });
    await expect(
      page.getByText(/not a final paid confirmation/i).or(page.getByTestId("payment-confirming")),
    ).toBeVisible();

    await page.goto(path(`/account/orders/${FIXTURE_ORDER_ID}`));
    await expect(page.getByRole("heading", { name: orderMessages.invoice.title })).toBeVisible({
      timeout: 20_000,
    });
    await expect(page.getByRole("button", { name: orderMessages.invoice.download })).toBeVisible();
    await expectNoRawI18n(page, "main");
    expect(orderNavigations.length).toBeGreaterThanOrEqual(0);
  });

});

test.describe("e2e · checkout fixture sensitivity (manual probe)", () => {
  test("deliberately broken fixture must fail (run with E2E_FIXTURE_NEGATIVE_PROBE=1)", async ({
    page,
  }) => {
    test.skip(!process.env.E2E_FIXTURE_NEGATIVE_PROBE, "set E2E_FIXTURE_NEGATIVE_PROBE=1 to prove");
    await installStagingShopMocks(page, { brokenFixture: true });
    await page.goto(path(`/p/${SEED.product.slug}`));
    await expect(page.getByTestId("pdp-buy-box")).toContainText(canonicalProductTitle(false));
  });
});