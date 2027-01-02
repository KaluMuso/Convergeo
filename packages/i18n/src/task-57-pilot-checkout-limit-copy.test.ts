import { beforeEach, describe, expect, it } from "vitest";

import checkoutEn from "../messages/en/checkout.json";
import type { Locale } from "./locales";
import { clearMessageCache, loadNamespace } from "./request";

const EN_CART_PILOT_LIMIT = checkoutEn.cart.pilotOrderLimit;
const EN_PAYMENT_PILOT_LIMIT = checkoutEn.checkout.payment.pilotOrderLimit;

const locales: Locale[] = ["en", "bem", "nya", "fr", "zh"];

type CheckoutRuntime = {
  cart: { pilotOrderLimit: string };
  checkout: { payment: { pilotOrderLimit: string } };
};

function runtimePilotTemplates(checkout: CheckoutRuntime): [string, string] {
  return [checkout.cart.pilotOrderLimit, checkout.checkout.payment.pilotOrderLimit];
}

describe("TASK 57 — pilot checkout cap copy (runtime, all locales)", () => {
  beforeEach(() => {
    clearMessageCache();
  });

  it.each(locales)(
    "%s shows the new English pilot cap copy without ⚠ on the page",
    async (locale) => {
      const checkout = (await loadNamespace(locale, "checkout")) as CheckoutRuntime;
      for (const template of runtimePilotTemplates(checkout)) {
        expect(template).toBe(
          template === checkout.cart.pilotOrderLimit ? EN_CART_PILOT_LIMIT : EN_PAYMENT_PILOT_LIMIT,
        );
        expect(template).toContain("{limit}");
        expect(template).not.toContain("⚠");
        expect(template).not.toMatch(/\ba single order\b/i);
        expect(template).toMatch(/checkout/i);
        expect(template).toMatch(/all shops/i);
      }
    },
  );
});
