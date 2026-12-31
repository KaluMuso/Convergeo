// @vitest-environment node
import { describe, expect, it } from "vitest";

import { matchesQuery, rowInDateRange } from "./filter-rows";

describe("admin list row filters", () => {
  it("matches query substrings case-insensitively", () => {
    expect(matchesQuery("Mulenga Fashion", "mul")).toBe(true);
    expect(matchesQuery("Mulenga Fashion", "zz")).toBe(false);
    expect(matchesQuery("Mulenga Fashion", "")).toBe(true);
  });

  it("filters rows by inclusive Lusaka calendar-day range", () => {
    const iso = "2026-06-15T12:00:00.000Z";
    expect(rowInDateRange(iso, "2026-06-01", "2026-06-30")).toBe(true);
    expect(rowInDateRange(iso, "2026-07-01", "2026-07-31")).toBe(false);
    expect(rowInDateRange(iso, "", "")).toBe(true);
  });
});
