import { describe, expect, it } from "vitest";

import { buyerStatusKey, readyStageCopy } from "./ready-stage";

describe("readyStageCopy", () => {
  it("keeps pickup wording for pickup orders", () => {
    expect(readyStageCopy("pickup", "Ready for pickup", "Waiting for the rider")).toBe(
      "Ready for pickup",
    );
  });

  it("uses rider wording for delivery, including after the rider has collected it", () => {
    expect(
      readyStageCopy(
        "delivery",
        "On the way to you",
        "Ready — waiting for the rider to collect it",
      ),
    ).toBe("Ready — waiting for the rider to collect it");
  });
});

describe("buyerStatusKey", () => {
  it("does not call a packed delivery order on the way", () => {
    expect(buyerStatusKey("delivery", "ready")).toBe("readyForRider");
    expect(buyerStatusKey("delivery", "shipped")).toBe("shipped");
    expect(buyerStatusKey("pickup", "ready")).toBe("ready");
  });
});
