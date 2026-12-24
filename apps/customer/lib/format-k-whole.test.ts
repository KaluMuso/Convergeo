import { describe, expect, it } from "vitest";

import { formatKWhole } from "./format-k-whole";

describe("formatKWhole", () => {
  it("drops .00 on whole kwacha", () => {
    expect(formatKWhole(50_000, { locale: "en-ZM" })).toBe("K500");
    expect(formatKWhole(123_400, { locale: "en-ZM" })).toBe("K1,234");
  });
  it("keeps decimals when there are ngwee", () => {
    expect(formatKWhole(50_050, { locale: "en-ZM" })).toBe("K500.50");
  });
});
