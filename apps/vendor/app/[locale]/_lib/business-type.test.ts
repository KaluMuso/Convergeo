import { describe, expect, it } from "vitest";

import {
  BUSINESS_TYPES,
  BUSINESS_TYPE_EMPTY_VARIANT,
  BUSINESS_TYPE_HOME_LINK,
  BUSINESS_TYPE_NAV_PRIORITY,
  businessTypeFromArchetype,
} from "./business-type";

describe("businessTypeFromArchetype", () => {
  it.each([
    ["market_trader", "shop"],
    ["registered_retailer", "shop"],
    ["manufacturer", "wholesaler"],
    ["importer_wholesaler", "wholesaler"],
    ["service_professional", "service_provider"],
    ["event_organiser", "event_organiser"],
    ["transporter", "transporter"],
    ["institution", "institution"],
  ])("maps %s to %s", (archetype, expected) => {
    expect(businessTypeFromArchetype(archetype)).toBe(expected);
  });

  it("returns null for missing or unknown archetypes (failure path)", () => {
    expect(businessTypeFromArchetype(null)).toBeNull();
    expect(businessTypeFromArchetype(undefined)).toBeNull();
    expect(businessTypeFromArchetype("")).toBeNull();
    expect(businessTypeFromArchetype("spaceship")).toBeNull();
    expect(businessTypeFromArchetype("__proto__")).toBeNull();
  });
});

describe("business type tables", () => {
  it("define every type in every table", () => {
    for (const type of BUSINESS_TYPES) {
      expect(BUSINESS_TYPE_HOME_LINK[type]).toMatch(/^\//);
      expect(BUSINESS_TYPE_EMPTY_VARIANT[type]).toBeTruthy();
      expect(BUSINESS_TYPE_NAV_PRIORITY[type]).toBeTruthy();
    }
  });
});
