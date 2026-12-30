import { expect, test } from "@playwright/test";

import { PRODUCT_ID, PRODUCT_TITLE } from "./data/vendor-first-listing.mjs";
import { ORIGINS } from "./origins";
import { signInScenario, stubRequests } from "./scenario-session";

test("an approved shop with no products can publish its first catalogue listing", async ({
  page,
  context,
  request,
}) => {
  await signInScenario(context, request, "vendor", "vendor_first_listing");
  await page.goto(`${ORIGINS.vendor}/en/listings/new`);

  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

  const search = page.getByRole("textbox").first();
  await search.fill("USB");
  await expect(page.getByRole("option", { name: PRODUCT_TITLE })).toBeVisible({ timeout: 60_000 });
  await page.getByRole("option", { name: PRODUCT_TITLE }).click();

  await expect(page.getByRole("heading", { name: PRODUCT_TITLE, level: 2 })).toBeVisible();

  await page.getByLabel("Your price (K)").fill("125");

  await page.getByRole("button", { name: "Start selling" }).click();

  await expect(
    page.locator("#vendor-main-content").getByText("Your product is on sale!"),
  ).toBeVisible({ timeout: 60_000 });
  await expect(page).toHaveURL(
    new RegExp(`/en/listings/[0-9a-f-]{36}/edit#photos`),
    { timeout: 30_000 },
  );

  const posts = (await stubRequests(request)).filter((call) => call.method === "POST");
  const created = posts.find((call) => call.path === "/vendor/listings");
  expect(created).toBeTruthy();
  expect(created!.body).toMatchObject({
    mode: "attach",
    product_id: PRODUCT_ID,
    publish: true,
    price_ngwee: 12_500,
  });
});