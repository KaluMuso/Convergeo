import { describe, expect, it } from "vitest";

import vendorMessages from "../../../../../packages/i18n/messages/en/vendor.json";

describe("vendor home + queue i18n", () => {
  it("exposes nested home and queue keys", () => {
    expect(vendorMessages.home.title).toBe("Today");
    expect(vendorMessages.queue.title).toBe("Orders");
    expect(vendorMessages.queue.filters.needsAction).toBe("To do");
  });

  it("uses honest sales labels on the vendor home dashboard", () => {
    expect(vendorMessages.home.takings.label).toBe("Customers paid");
    expect(vendorMessages.home.analytics.gmv).toBe("Sales (item value)");
    expect(vendorMessages.home.analytics.earn).toBe("You earn");
    expect(vendorMessages.analytics.cards.sales).toBe("Sales (item value)");
  });
});
