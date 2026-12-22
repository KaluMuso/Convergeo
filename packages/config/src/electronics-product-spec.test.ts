import { describe, expect, it } from "vitest";

import {
  ELECTRONICS_SPEC_KEYS,
  electronicsSpecToRecord,
  EMPTY_ELECTRONICS_SPEC,
  isElectronicsCategoryPath,
  isReservedElectronicsSpecKey,
  mergeElectronicsAndFreeformSpec,
  parseElectronicsSpecFromRecord,
} from "./electronics-product-spec";

describe("electronics-product-spec", () => {
  it("round-trips standardized keys", () => {
    const values = {
      ...EMPTY_ELECTRONICS_SPEC,
      warranty: "24 months",
      wattage: "100 W",
      model: "SP-100",
      installationAvailable: "yes" as const,
    };
    const record = electronicsSpecToRecord(values);
    expect(record).toEqual({
      warranty: "24 months",
      wattage: "100 W",
      model: "SP-100",
      installation_available: "yes",
    });
    expect(parseElectronicsSpecFromRecord(record)).toMatchObject({
      warranty: "24 months",
      wattage: "100 W",
      model: "SP-100",
      installationAvailable: "yes",
    });
  });

  it("merges freeform details without clobbering reserved keys", () => {
    const merged = mergeElectronicsAndFreeformSpec(
      { warranty: "12 mo", wattage: "50 W" },
      { colour: "Black", warranty: "ignored" },
    );
    expect(merged).toEqual({ warranty: "12 mo", wattage: "50 W", colour: "Black" });
  });

  it("keeps an all-blank form valid as an empty spec, not an error", () => {
    expect(mergeElectronicsAndFreeformSpec({}, {})).toEqual({});
  });

  it("detects electronics category paths and reserved keys", () => {
    expect(isElectronicsCategoryPath("electronics/solar-power")).toBe(true);
    expect(isElectronicsCategoryPath("fashion")).toBe(false);
    expect(isReservedElectronicsSpecKey("Wattage")).toBe(true);
    expect(ELECTRONICS_SPEC_KEYS).toContain("installation_available");
  });
});
