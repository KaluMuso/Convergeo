import { expect, test } from "@playwright/test";

import { ORDER_ID } from "./data/vendor.mjs";
import { ORIGINS } from "./origins";
import { signIn, stubRequests } from "./session";

test("a shop accepts a cash order, packs it and sends it", async ({ page, context, request }) => {
  await signIn(context, request, "vendor");
  await page.goto(`${ORIGINS.vendor}/en/orders/${ORDER_ID}`);
  const status = page.getByTestId("vendor-order-status");
  await expect(status).toHaveAttribute("data-status", "placed");

  await page.getByTestId("vendor-order-action-confirm").click();
  await expect(status).toHaveAttribute("data-status", "confirmed");
  await page.getByTestId("vendor-order-action-pack").click();
  await expect(status).toHaveAttribute("data-status", "processing");

  await page.getByTestId("vendor-order-action-ship").click();
  await page.getByTestId("vendor-order-ship-tracking").fill("Journey courier 1");
  await page.getByTestId("vendor-order-ship-submit").click();
  await expect(status).toHaveAttribute("data-status", "shipped");

  const sent = (await stubRequests(request)).filter((call) => call.method === "POST");
  expect(sent.map((call) => call.path.split("/").pop())).toEqual(["confirm", "pack", "ship"]);
  expect(sent.every((call) => call.role === "vendor")).toBe(true);
  expect(sent[2]!.body).toEqual({ tracking_note: "Journey courier 1" });
});

test("a signed-out visitor cannot open a shop's order", async ({ page }) => {
  await page.goto(`${ORIGINS.vendor}/en/orders/${ORDER_ID}`);
  await expect(page).toHaveURL(/\/en\/login/);
});
