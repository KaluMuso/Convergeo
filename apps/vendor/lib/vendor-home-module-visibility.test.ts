import { describe, expect, it } from "vitest";

import {
  isVendorHomeModuleVisible,
  visibleVendorHomeModules,
} from "./vendor-home-module-visibility";

const navOff = { services: false, events: false };
const navOn = { services: true, events: true };
const kycNone = { wholesale: false, organiseEvents: false };
const kycFull = { wholesale: true, organiseEvents: true };

describe("visibleVendorHomeModules", () => {
  it("always includes products", () => {
    expect(visibleVendorHomeModules({ nav: navOff, kyc: kycNone })).toEqual(["products"]);
  });

  it("adds services only when the platform flag is on", () => {
    expect(visibleVendorHomeModules({ nav: { ...navOff, services: true }, kyc: kycNone })).toEqual([
      "products",
      "services",
    ]);
  });

  it("adds events when events_live and organise_events capability are both true", () => {
    expect(visibleVendorHomeModules({ nav: { ...navOff, events: true }, kyc: kycNone })).toEqual([
      "products",
    ]);
    expect(
      visibleVendorHomeModules({ nav: navOn, kyc: { ...kycNone, organiseEvents: true } }),
    ).toEqual(["products", "services", "events"]);
  });

  it("adds wholesale when KYC capability allows", () => {
    expect(visibleVendorHomeModules({ nav: navOff, kyc: kycFull })).toEqual([
      "products",
      "wholesale",
    ]);
  });
});

describe("isVendorHomeModuleVisible", () => {
  it("matches the list helper", () => {
    const input = { nav: navOn, kyc: kycFull };
    expect(isVendorHomeModuleVisible("products", input)).toBe(true);
    expect(isVendorHomeModuleVisible("events", input)).toBe(true);
    expect(isVendorHomeModuleVisible("wholesale", input)).toBe(true);
  });
});
