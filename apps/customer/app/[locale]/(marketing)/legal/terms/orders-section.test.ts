import { describe, expect, it } from "vitest";

import { ordersSectionBody } from "./orders-section";

const body =
  "When you place an order, you enter a contract with the vendor. Track your order status in your account.";
const note = "Cash on delivery may be offered for eligible orders up to K500.";

describe("ordersSectionBody", () => {
  it("leaves cash on delivery off the terms while pay_at_door is off", () => {
    expect(ordersSectionBody(body, note, false)).toBe(body);
    expect(ordersSectionBody(body, note, false).toLowerCase()).not.toContain("cash on delivery");
  });

  it("adds the cash sentence only when pay_at_door is on", () => {
    expect(ordersSectionBody(body, note, true)).toBe(`${body} ${note}`);
  });
});
