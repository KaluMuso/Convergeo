import { describe, expect, it } from "vitest";

import { slaTone } from "./sla-tone";

describe("slaTone", () => {
  it("maps SLA badges to traffic-light tones", () => {
    expect(slaTone("on_track")).toBe("success");
    expect(slaTone("due_soon")).toBe("warning");
    expect(slaTone("overdue")).toBe("danger");
  });

  it("degrades unknown or empty badges to neutral", () => {
    expect(slaTone("unknown")).toBe("neutral");
    expect(slaTone("")).toBe("neutral");
    expect(slaTone("archived")).toBe("neutral");
  });
});
