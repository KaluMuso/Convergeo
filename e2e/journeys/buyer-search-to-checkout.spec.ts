import { expect, test } from "@playwright/test";

import {
  completeFulfilmentStep,
  completePaymentStep,
  placeOrderFromReview,
} from "../fixtures/checkout";

import { SLUG, TITLE } from "./data/customer.mjs";
import { ORIGINS } from "./origins";
import { signIn, stubRequests } from "./session";

test("a signed-in buyer finds a product and orders it, paying cash on delivery", async ({
  page,
  context,
  request,
}) => {
  await signIn(context, request, "customer");

  await page.goto(`${ORIGINS.customer}/en/search?q=kettle`);
  // The page is visible before it is interactive; a click in that gap can be lost.
  await page.waitForLoadState("networkidle");
  await page
    .getByRole("link", { name: new RegExp(TITLE, "i") })
    .first()
    .click();
  await expect(page).toHaveURL(new RegExp(`/en/p/${SLUG}`));

  await page.getByTestId("pdp-add-to-cart").click();
  await expect(page.getByTestId("pdp-add-to-cart-success")).toBeVisible();

  await page.goto(`${ORIGINS.customer}/en/cart`);
  await expect(page.getByTestId("cart-vendor-groups")).toContainText(TITLE);
  await page.waitForLoadState("networkidle");
  await page
    .getByRole("button", { name: "Go to checkout" })
    .filter({ visible: true })
    .first()
    .click();
  await expect(page).toHaveURL(/\/en\/checkout/);

  await completeFulfilmentStep(page, 60_000);
  await completePaymentStep(page, { payment: "cod", stepTimeout: 60_000 });
  await placeOrderFromReview(page, { payment: "cod", stepTimeout: 60_000 }, null);
  await expect(page.getByTestId("payment-cod")).toContainText("K280.00");

  const posts = (await stubRequests(request)).filter((call) => call.method === "POST");
  const orders = posts.filter((call) => call.path === "/orders");
  expect(orders).toHaveLength(1);
  expect(orders[0]!.role).toBe("customer");
  // What the real API requires to create the order.
  expect(orders[0]!.body).toMatchObject({
    method: "cod",
    session_id: expect.any(String),
    idempotency_key: expect.stringMatching(/.+/),
    address_id: "address-1",
    groups: [expect.objectContaining({ vendor_id: expect.any(String) })],
  });
  const added = posts.filter((call) => call.path === "/cart/items");
  expect(added).toHaveLength(1);
  expect(added[0]!.body).toMatchObject({ listing_id: expect.any(String), qty: 1 });
});
