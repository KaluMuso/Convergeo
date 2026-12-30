import { describe, expect, it } from "vitest";

import checkoutEn from "./checkout.json";

describe("TASK 57 — pilot checkout cap copy (English)", () => {
  const cartTemplate = checkoutEn.cart.pilotOrderLimit;
  const paymentTemplate = checkoutEn.checkout.payment.pilotOrderLimit;

  it("describes the whole checkout across all shops, not a single order", () => {
    for (const template of [cartTemplate, paymentTemplate]) {
      expect(template).toContain("{limit}");
      expect(template).not.toMatch(/\ba single order\b/i);
      expect(template).toMatch(/checkout/i);
      expect(template).toMatch(/all shops/i);
    }
  });
});
