import { describe, expect, it } from "vitest";

import { suppliesBlackChromeClass } from "./supplies-chrome";

describe("supplies black chrome", () => {
  it("stays off unless vertical shell v2 is on", () => {
    expect(suppliesBlackChromeClass(false)).toBe("");
  });

  it("paints a pure black ground when the flag is on", () => {
    const chrome = suppliesBlackChromeClass(true);
    expect(chrome).toContain("[--bg:#000000]");
    expect(chrome).toContain("bg-bg");
    expect(chrome).toContain("[--text:#fafafa]");
  });
});
