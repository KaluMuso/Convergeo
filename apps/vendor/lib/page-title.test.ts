import { describe, expect, it } from "vitest";

import vendorMessages from "../../../packages/i18n/messages/en/vendor.json";

import { vendorTabTitle } from "./page-title";

const VENDOR_APP = "Convergeo Vendor";

function collectMetaTitles(node: unknown, out: string[] = []): string[] {
  if (!node || typeof node !== "object") return out;
  for (const [key, value] of Object.entries(node as Record<string, unknown>)) {
    if (key === "title" && typeof value === "string" && value.includes("Convergeo")) {
      out.push(value);
    } else if (value && typeof value === "object") {
      collectMetaTitles(value, out);
    }
  }
  return out;
}

describe("vendorTabTitle", () => {
  it("strips legacy brand suffixes from i18n meta titles", () => {
    for (const raw of collectMetaTitles(vendorMessages)) {
      const segment = vendorTabTitle(raw);
      expect(segment).not.toMatch(/\s+[—–-]\s+Convergeo/u);
      expect(segment.toLowerCase()).not.toContain(VENDOR_APP.toLowerCase());
    }
  });

  it("leaves heading-only strings unchanged", () => {
    expect(vendorTabTitle("Order queue — Convergeo Vendor")).toBe("Order queue");
    expect(vendorTabTitle("Create event")).toBe("Create event");
    expect(vendorTabTitle("")).toBe("");
  });
});
