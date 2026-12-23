import { describe, expect, it } from "vitest";

import { formatSpecRowValue, resolveSpecRowLabel } from "./spec-display";

const labels = {
  keys: {
    warranty: "Warranty",
    wattage: "Wattage",
    capacity: "Capacity",
    model: "Model",
    installation_available: "Installation available",
  },
  installationYes: "Yes",
  installationNo: "No",
};

describe("spec-display", () => {
  it("uses catalog labels for standardized keys", () => {
    expect(resolveSpecRowLabel("warranty", labels)).toBe("Warranty");
    expect(formatSpecRowValue("installation_available", "yes", labels)).toBe("Yes");
  });
});
