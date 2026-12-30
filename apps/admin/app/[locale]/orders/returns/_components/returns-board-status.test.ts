import { describe, expect, it } from "vitest";

import { returnStatusLabel } from "./returns-board-status";

const t = (key: string) => key;

describe("returnStatusLabel", () => {
  it("maps known return statuses to staff copy", () => {
    expect(returnStatusLabel("requested", t)).toBe("statusRequested");
    expect(returnStatusLabel("approved", t)).toBe("statusApproved");
  });

  it("uses neutral copy for unknown statuses instead of raw codes", () => {
    expect(returnStatusLabel("mystery_future_state", t)).toBe("statusUnknown");
  });
});
