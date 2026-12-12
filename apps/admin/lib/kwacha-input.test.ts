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
    ["19.99", 1999],
    ["1.15", 115],
    ["8.2", 820],
    ["4.35", 435],
    ["999999999.99", 99999999999],
    ["1,234,567.5", 123456750],
  ])("converts %s to %d ngwee", (input, expected) => {
    expect(kwachaToNgwee(input)).toBe(expected);
  });

  it.each([
    "",
    "0",
    "0.00",
    "-5",
    "1.234",
    "abc",
    "1e3",
    "K50",
    "5.",
    "1.005",
    "12,50",
    "1,23",
    ",5",
    "1,2345",
    "1234567890",
    "1,,000",
  ])("rejects %j", (input) => {
    expect(kwachaToNgwee(input)).toBeNull();
  });
});
