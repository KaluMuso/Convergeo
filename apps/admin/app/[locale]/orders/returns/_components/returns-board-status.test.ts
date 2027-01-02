import { describe, expect, it } from "vitest";

import { returnStatusLabel } from "./returns-board-status";

const t = (key: string) => key;

describe("returnStatusLabel", () => {
  it("maps known return statuses to staff copy", () => {
    expect(returnStatusLabel("requested", 1, t)).toBe("statusRequested");
    expect(returnStatusLabel("approved", 1, t)).toBe("statusApproved");
  });

  it("uses neutral copy for unknown statuses instead of raw codes", () => {
    expect(returnStatusLabel("mystery_future_state", 1, t)).toBe("statusUnknown");
  });
});
