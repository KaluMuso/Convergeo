import { describe, expect, it } from "vitest";

import { detectZambiaNetwork, isNetworkMismatch } from "./zambia-network";

describe("detectZambiaNetwork", () => {
  it.each([
    ["961234567", "mtn"],
    ["0961234567", "mtn"],
    ["+260761234567", "mtn"],
    ["971715270", "airtel"],
    ["0971715270", "airtel"],
    ["260771234567", "airtel"],
    ["951234567", "zamtel"],
    ["0951234567", "zamtel"],
  ])("%s → %s", (input, expected) => {
    expect(detectZambiaNetwork(input)).toBe(expected);
  });

  it("detects from the first two national digits while typing", () => {
    expect(detectZambiaNetwork("9")).toBeNull();
    expect(detectZambiaNetwork("97")).toBe("airtel");
  });

  it("returns null for unknown prefixes and empty input", () => {
    expect(detectZambiaNetwork("")).toBeNull();
    expect(detectZambiaNetwork("981234567")).toBeNull();
    expect(detectZambiaNetwork("211234567")).toBeNull();
  });
});

describe("isNetworkMismatch", () => {
  it("flags an Airtel number with MTN chosen (order 13645793)", () => {
    expect(isNetworkMismatch("0971715270", "mtn")).toBe(true);
  });
  it("accepts a matching network and never flags an undetected one", () => {
    expect(isNetworkMismatch("0971715270", "airtel")).toBe(false);
    expect(isNetworkMismatch("9", "mtn")).toBe(false);
  });
});
