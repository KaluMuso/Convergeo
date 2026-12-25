import { readFileSync } from "node:fs";

import { checkoutSurface, waitForCheckoutStep } from "../fixtures/checkout";
import { installMockCheckoutApi } from "../fixtures/checkout-api-mock";
import { path } from "../fixtures/env";
import { assertNoAccidentalRealMoney, installMockBuyerSession } from "../fixtures/payment-fixtures";
import { expectNoRawI18n } from "../fixtures/raw-i18n";
import { expect, test } from "../fixtures/test-base";

import type { Page } from "@playwright/test";

test.use({ serviceWorkers: "block", viewport: { width: 360, height: 800 } });

const contactCopy = (
  JSON.parse(
    readFileSync(new URL("../../packages/i18n/messages/en/checkout.json", import.meta.url), "utf8"),
  ) as {
    checkout: {
      contact: {
        needContactPhone: string;
        saveContactPhone: string;
        nationalNumber: string;
        phoneMismatch: string;
      };
    };
  }
).checkout.contact;

/** A cart that answers every read the same way, so the wizard settles. */
async function mockStableCart(page: Page): Promise<void> {
  const reply = (body: unknown) => ({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
  await page.route("**/cart", async (route) => {
    const request = route.request();
    if (request.method() !== "GET" || request.resourceType() === "document") {
      return route.fallback();
    }
    await route.fulfill(
      reply({
        cart_id: "e2e-cart",
        items: [],
        vendor_groups: [],
        subtotal_ngwee: 0,
        conflicts: [],
      }),
    );
  });
  await page.route("**/cart/revalidate", (route) => route.fulfill(reply({ notices: [] })));
}

/**
 * Checkout contact step for a signed-in buyer whose account has no phone: the
 * API's 422 refusals are shown on the step, and a corrected number moves the
 * wizard on. Mock API and mock session, so no backend or OTP is needed.
 */
test.describe("e2e · checkout contact step (mock API)", () => {
  test.beforeEach(() => assertNoAccidentalRealMoney());

  test("shows each refusal in plain words, then continues to fulfilment", async ({ page }) => {
    await installMockBuyerSession(page, { withoutAccountPhone: true });
    await mockStableCart(page);
    const calls = await installMockCheckoutApi(page, {
      subtotalNgwee: 25_000,
      contactRefusals: {
        "": {
          code: "checkout.phone_required",
          message: "A verified phone number is required for checkout",
          details: { unverified_allowed: true, field: "phone" },
        },
        "+260971111111": {
          code: "checkout.phone_mismatch",
          message: "Phone does not match account",
          details: { field: "phone" },
        },
      },
    });

    await page.goto(path("/checkout"));
    await expect(checkoutSurface(page)).toBeVisible({ timeout: 30_000 });

    const phoneForm = page.getByTestId("checkout-contact-add-phone");
    await expect(phoneForm).toBeVisible({ timeout: 30_000 });
    await expect(phoneForm).toContainText(contactCopy.needContactPhone);
    // A cart re-read remounts the step and clears the field, so let it finish first.
    await page.waitForLoadState("networkidle");

    const national = page.getByLabel(contactCopy.nationalNumber);
    const save = page.getByRole("button", { name: contactCopy.saveContactPhone });
    await national.fill("971111111");
    await save.click();
    await expect(page.getByText(contactCopy.phoneMismatch)).toBeVisible();
    await expect(national).toHaveAttribute("aria-invalid", "true");

    await national.fill("972222222");
    await save.click();
    await waitForCheckoutStep(page, "fulfilment", 30_000);
    expect(calls.contacts.at(-1)).toBe("+260972222222");
    await expectNoRawI18n(page, "main");
  });
});
