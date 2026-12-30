import { expect, test } from "@playwright/test";

import {
  completeFulfilmentStep,
  completePaymentStep,
  placeOrderFromReview,
} from "../fixtures/checkout";

import { GROUP_ID, ORDER_ID, SLUG, TITLE } from "./data/customer-momo-retry.mjs";
import { clickWhenInteractive } from "./interactive";
import { ORIGINS } from "./origins";
import { signInScenario, stubRequests, stubState } from "./scenario-session";

test("a failed MoMo attempt leaves one order, then retry pays once", async ({
  page,
  context,
  request,
}) => {
  await signInScenario(context, request, "customer", "customer_momo_retry");

  await page.goto(`${ORIGINS.customer}/en/p/${SLUG}`);
  await expect(page.getByRole("heading", { name: TITLE, level: 1 })).toBeVisible();

  await clickWhenInteractive(page.getByTestId("pdp-add-to-cart"));
  await page.goto(`${ORIGINS.customer}/en/cart`);
  await clickWhenInteractive(
    page.getByRole("button", { name: "Go to checkout" }).filter({ visible: true }),
  );

  await completeFulfilmentStep(page, 60_000);
  await completePaymentStep(page, { payment: "momo", rail: "mtn", stepTimeout: 60_000 });
  await placeOrderFromReview(page, { payment: "momo", stepTimeout: 60_000 }, "970000001");

  await expect(page.getByTestId("payment-failed").or(page.getByTestId("ussd-wait"))).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByTestId("payment-failed")).toBeVisible({ timeout: 90_000 });

  const afterFail = await stubState(request);
  expect(afterFail.order_count).toBe(1);
  expect(afterFail.payment_success_count).toBe(0);
  expect(afterFail.stock_qty).toBe(5);

  await page.getByTestId("payment-retry-button").click();
  await expect(
    page.getByTestId("ussd-wait").or(page.getByTestId("payment-confirming")).first(),
  ).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("payment-confirming")).toBeVisible({ timeout: 120_000 });
  await expect(page.getByTestId("payment-cod")).toHaveCount(0);

  await expect(page).toHaveURL(new RegExp(`/en/account/orders/${ORDER_ID}|/en/checkout/pending/${GROUP_ID}`), {
    timeout: 120_000,
  });

  const posts = (await stubRequests(request)).filter((call) => call.method === "POST");
  expect(posts.filter((call) => call.path === "/orders")).toHaveLength(1);
  expect(posts.filter((call) => call.path === "/payments/retry")).toHaveLength(2);

  const afterPay = await stubState(request);
  expect(afterPay.order_count).toBe(1);
  expect(afterPay.payment_success_count).toBe(1);
  expect(afterPay.stock_qty).toBe(4);
});