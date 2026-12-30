import { describe, expect, it } from "vitest";

import ordersMessages from "../../../../../../../../packages/i18n/messages/en/orders.json";

import { orderHelpBodyKey, postDeliveryActionsTitleKey } from "./order-buyer-screen-copy";

function nestedMessage(key: string): string {
  const parts = key.split(".");
  let node: unknown = ordersMessages;
  for (const part of parts) {
    node = (node as Record<string, unknown>)[part];
  }
  return node as string;
}

describe("orderHelpBodyKey", () => {
  it("uses pickup-ready copy instead of dispatch wording for ready-to-collect orders", () => {
    expect(orderHelpBodyKey("ready", "pickup")).toBe("help.beforePickupCollect");
    const body = nestedMessage(orderHelpBodyKey("ready", "pickup"));
    expect(body.toLowerCase()).not.toContain("sent out");
    expect(body.toLowerCase()).toMatch(/collect|shop|pickup/);
  });

  it("keeps before-dispatch copy for delivery orders still at the seller", () => {
    expect(orderHelpBodyKey("ready", "delivery")).toBe("help.beforeDispatch");
  });

  it.each(["placed", "confirmed", "processing"] as const)(
    "uses shop-collection help for pickup while status is %s (never sent-out wording)",
    (status) => {
      expect(orderHelpBodyKey(status, "pickup")).toBe("help.beforePickupCollect");
      const body = nestedMessage(orderHelpBodyKey(status, "pickup"));
      expect(body.toLowerCase()).not.toContain("sent out");
    },
  );
});

describe("postDeliveryActionsTitleKey", () => {
  it("uses in-transit title while shipped so it does not read as already delivered", () => {
    expect(postDeliveryActionsTitleKey("shipped")).toBe("detail.actionsTitleInTransit");
    const title = nestedMessage(postDeliveryActionsTitleKey("shipped"));
    expect(title.toLowerCase()).not.toBe("after it arrives");
    expect(title.toLowerCase()).not.toContain("after it arrives");
  });

  it("keeps after-arrival title once delivered", () => {
    expect(postDeliveryActionsTitleKey("delivered")).toBe("detail.actionsTitle");
    expect(nestedMessage("detail.actionsTitle")).toBe("After it arrives");
  });
});
