import { describe, expect, it } from "vitest";

import { lusakaDayEndIso, lusakaDayEndMs, lusakaDayStartIso, lusakaDayStartMs } from "./datetime";

describe("lusaka day bounds", () => {
  it("maps a picked yyyy-mm-dd to start and end instants in UTC+2", () => {
    expect(lusakaDayStartIso("2026-12-12")).toBe("2026-12-12T00:00:00+02:00");
    expect(lusakaDayEndIso("2026-12-12")).toBe("2026-12-12T23:59:59.999+02:00");
    expect(lusakaDayStartMs("2026-12-12")).toBe(Date.parse("2026-12-11T22:00:00.000Z"));
    expect(lusakaDayEndMs("2026-12-12")).toBe(Date.parse("2026-12-12T21:59:59.999Z"));
  });

  it("rejects non ISO-day strings", () => {
    expect(lusakaDayStartIso("12/12/2026")).toBeNull();
    expect(lusakaDayEndMs("")).toBeNull();
  });
});
