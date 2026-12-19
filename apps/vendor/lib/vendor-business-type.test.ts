import { describe, expect, it } from "vitest";

import {
  inferVendorBusinessTypeFromArchetype,
  isVendorBusinessType,
  mapVendorTypeToBusinessArchetype,
  resolveVendorBusinessType,
} from "./vendor-business-type";

describe("vendor-business-type", () => {
  it("recognises canonical type slugs", () => {
    expect(isVendorBusinessType("shop")).toBe(true);
    expect(isVendorBusinessType("transporter")).toBe(true);
    expect(isVendorBusinessType("market_trader")).toBe(false);
  });

  it("maps UX types to business_archetype for KYC persistence", () => {
    expect(mapVendorTypeToBusinessArchetype("shop")).toBe("registered_retailer");
    expect(mapVendorTypeToBusinessArchetype("wholesaler")).toBe("importer_wholesaler");
    expect(mapVendorTypeToBusinessArchetype("service_provider")).toBe("service_professional");
    expect(mapVendorTypeToBusinessArchetype("event_organiser")).toBe("event_organiser");
    expect(mapVendorTypeToBusinessArchetype("transporter")).toBe("market_trader");
    expect(mapVendorTypeToBusinessArchetype("institution")).toBe("registered_retailer");
  });

  it("infers type from legacy archetype when local preference is missing", () => {
    expect(inferVendorBusinessTypeFromArchetype("importer_wholesaler")).toBe("wholesaler");
    expect(inferVendorBusinessTypeFromArchetype("unknown")).toBeNull();
  });

  it("prefers explicit stored type over archetype inference", () => {
    expect(
      resolveVendorBusinessType({
        preferred: "institution",
        businessArchetype: "registered_retailer",
      }),
    ).toBe("institution");
    expect(
      resolveVendorBusinessType({
        preferred: null,
        businessArchetype: "service_professional",
      }),
    ).toBe("service_provider");
  });
});
