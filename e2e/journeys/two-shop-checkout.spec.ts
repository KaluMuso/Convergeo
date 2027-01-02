import { expect, test } from "@playwright/test";

import {
  completeFulfilmentStep,
  completePaymentStep,
  placeOrderFromReview,
} from "../fixtures/checkout";

import {
  DELIVERY_A_NGWEE,
  GROUP_ID,
  PRICE_A_NGWEE,
  PRICE_B_NGWEE,
  SLUG_A,
  SLUG_B,
  TITLE_A,
  TITLE_B,
  VENDOR_A,
  VENDOR_B,
} from "./data/customer-two-shop.mjs";
import { clickWhenInteractive } from "./interactive";
import { ORIGINS } from "./origins";
import { signInScenario, stubRequests, stubState } from "./scenario-session";

const formatNgwee = (ngwee: number) => `K${(ngwee / 100).toFixed(2)}`;

test("one cart from two shops splits into two orders with matching totals", async ({
  page,
  context,
  request,
}) => {
  await signInScenario(context, request, "customer", "customer_two_shop");

  const addFromPdp = async (slug: string) => {
    await page.goto(`${ORIGINS.customer}/en/p/${slug}`);
    await clickWhenInteractive(page.getByTestId("pdp-add-to-cart"));
    await expect(page.getByTestId("pdp-add-to-cart-success")).toBeVisible();
    const cartDialog = page.getByRole("dialog", { name: /cart summary/i });
    if (await cartDialog.isVisible()) {
      await page.getByRole("button", { name: /close cart/i }).click();
    }
  };

  await addFromPdp(SLUG_A);
  await addFromPdp(SLUG_B);

  await page.goto(`${ORIGINS.customer}/en/cart`);
  const groups = page.getByTestId("cart-vendor-groups");
  await expect(groups).toContainText(TITLE_A);
  await expect(groups).toContainText(TITLE_B);

  const expectedSubtotal = PRICE_A_NGWEE + PRICE_B_NGWEE;
  const expectedTotal = expectedSubtotal + DELIVERY_A_NGWEE;

  await clickWhenInteractive(
    page.getByRole("button", { name: "Go to checkout" }).filter({ visible: true }),
  );
  await expect(page).toHaveURL(/\/en\/checkout/);

  await completeFulfilmentStep(page, 60_000);
  await completePaymentStep(page, { payment: "cod", stepTimeout: 60_000 });

  const reviewShell = page.locator('ol:has(> li[aria-current="step"])').locator("xpath=../..");
  await expect(reviewShell).toContainText(formatNgwee(expectedTotal));
  await expect(reviewShell).toContainText(formatNgwee(PRICE_A_NGWEE));
  await expect(reviewShell).toContainText(formatNgwee(PRICE_B_NGWEE));

  await placeOrderFromReview(page, { payment: "cod", stepTimeout: 60_000 }, null);

  await expect(page.getByTestId("payment-cod")).toBeVisible();
  await expect(page.getByTestId("payment-cod")).toContainText("K280.00");
  expect(expectedTotal).toBe(PRICE_A_NGWEE + PRICE_B_NGWEE + DELIVERY_A_NGWEE);

  const posts = (await stubRequests(request)).filter((call) => call.method === "POST");
  const orderPost = posts.find((call) => call.path === "/orders");
  expect(orderPost).toBeTruthy();
  expect(orderPost!.body).toMatchObject({
    method: "cod",
    session_id: GROUP_ID,
    groups: expect.arrayContaining([
      expect.objectContaining({ vendor_id: expect.any(String), fulfilment: expect.any(String) }),
    ]),
  });
  const placedGroups = (orderPost!.body as { groups: Array<{ vendor_id: string }> }).groups;
  expect(placedGroups).toHaveLength(2);

  const vendorIds = new Set(placedGroups.map((group) => group.vendor_id));
  expect(vendorIds.size).toBe(2);

  const paymentStep = posts.find((call) => call.path === "/checkout/steps/payment");
  expect(paymentStep?.body).toMatchObject({ method: "cod" });

  const fulfilmentStep = posts.find((call) => call.path === "/checkout/steps/fulfilment");
  const fulfilmentGroups =
    (fulfilmentStep?.body as { groups?: unknown[] } | undefined)?.groups ?? [];
  expect(fulfilmentGroups).toHaveLength(2);

  const placed = (await stubState(request)).placed_orders as Array<{
    vendor_id: string;
    subtotal_ngwee: number;
    delivery_fee_ngwee: number;
    line_total_ngwee: number;
  }>;
  expect(placed).toHaveLength(2);
  const shopA = placed.find((row) => row.vendor_id === VENDOR_A);
  const shopB = placed.find((row) => row.vendor_id === VENDOR_B);
  expect(shopA).toMatchObject({
    subtotal_ngwee: PRICE_A_NGWEE,
    delivery_fee_ngwee: DELIVERY_A_NGWEE,
    line_total_ngwee: PRICE_A_NGWEE + DELIVERY_A_NGWEE,
  });
  expect(shopB).toMatchObject({
    subtotal_ngwee: PRICE_B_NGWEE,
    delivery_fee_ngwee: 0,
    line_total_ngwee: PRICE_B_NGWEE,
  });
  expect(shopA!.line_total_ngwee + shopB!.line_total_ngwee).toBe(expectedTotal);
  expect((await stubState(request)).checkout_total_ngwee).toBe(expectedTotal);
});
