import { describe, expect, it } from "vitest";

import { parseTpinInput } from "./platform-tpin";

describe("parseTpinInput", () => {
  it("accepts 10 digits and ignores spaces", () => {
    expect(parseTpinInput("1002 003004")).toEqual({ ok: true, tpin: "1002003004" });
  });
  it("treats blank as clear", () => {
    expect(parseTpinInput("   ")).toEqual({ ok: true, tpin: null });
  });
  it.each(["12345", "12345678901", "abcdefghij", "١٢٣٤٥٦٧٨٩٠", "1002-003004"])(
    "rejects %s",
    (bad) => {
      expect(parseTpinInput(bad)).toEqual({ ok: false });
    },
  );
});
