import { describe, expect, it } from "vitest";

import { returnStatusLabel } from "./returns-board-status";

const t = (key: string) => key;

describe("returnStatusLabel requested by lane", () => {
  it("lane 1 requested waits for the shop", () => {
    expect(returnStatusLabel("requested", 1, t)).toBe("statusRequested");
  });

  it("lane 2 requested tells staff to check the order for the refund", () => {
    expect(returnStatusLabel("requested", 2, t)).toBe("statusRequestedChangeOfMind");
  });

  it("uses neutral copy for requested when the lane is unknown", () => {
    expect(returnStatusLabel("requested", 9, t)).toBe("statusUnknown");
  });
});
