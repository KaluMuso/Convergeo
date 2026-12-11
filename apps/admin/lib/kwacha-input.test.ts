import { describe, expect, it } from "vitest";

import { kwachaToNgwee } from "./kwacha-input";

describe("kwachaToNgwee", () => {
  it.each([
    ["150", 15000],
    ["150.5", 15050],
    ["1.10", 110],
    ["0.01", 1],
    ["1,250.00", 125000],
    [" 20 ", 2000],
  ])("converts %s to %d ngwee", (input, expected) => {
    expect(kwachaToNgwee(input)).toBe(expected);
  });

  it.each(["", "0", "0.00", "-5", "1.234", "abc", "1e3", "K50", "5."])("rejects %j", (input) => {
    expect(kwachaToNgwee(input)).toBeNull();
  });
});
