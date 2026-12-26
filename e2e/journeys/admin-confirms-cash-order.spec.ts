import { expect, test } from "@playwright/test";

import { ORDER_ID } from "./data/admin.mjs";
import { ORIGINS } from "./origins";
import { signIn, stubRequests } from "./session";

test("an admin records the phone call for a cash order", async ({ page, context, request }) => {
  await signIn(context, request, "admin");
  await page.goto(`${ORIGINS.admin}/en/orders/${ORDER_ID}`);

  const panel = page.getByTestId("cod-phone-confirm");
  await expect(panel.getByTestId("cod-checkout-phone")).toContainText("+260970000001");
  await panel.getByTestId("cod-phone-confirm-button").click();
  await expect(panel.getByTestId("cod-phone-confirmed-at")).toBeVisible();
  await expect(panel.getByTestId("cod-phone-confirm-button")).toHaveCount(0);

  const sent = (await stubRequests(request)).filter((call) => call.method === "POST");
  expect(sent.map((call) => [call.path, call.role])).toEqual([
    [`/admin/orders/${ORDER_ID}/cod/confirm-phone`, "admin"],
  ]);
});
