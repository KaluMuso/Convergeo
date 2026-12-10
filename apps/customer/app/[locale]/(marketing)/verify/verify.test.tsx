import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VendorVerifyBadge } from "./_components/vendor-verify-badge";
import { kycLevelKey, normalizeShopSlug, pickPublicVendorTrust } from "./_lib/public-vendor-trust";

describe("normalizeShopSlug", () => {
  it("accepts lowercase handles with hyphens", () => {
    expect(normalizeShopSlug("  Lusaka-Electronics  ")).toBe("lusaka-electronics");
  });

  it("rejects invalid handles", () => {
    expect(normalizeShopSlug("bad slug")).toBeNull();
    expect(normalizeShopSlug("../admin")).toBeNull();
  });
});

describe("pickPublicVendorTrust", () => {
  it("keeps only public trust fields", () => {
    const picked = pickPublicVendorTrust({
      vendor: {
        slug: "demo-shop",
        display_name: "Demo Shop",
        logo_url: "shops/demo",
        verified: true,
        kyc_tier: 2,
        created_at: "2026-01-15T10:00:00Z",
        whatsapp_msisdn: "+260970000000",
        business_id: "secret-uuid",
        vendor_locations: [{ phone: "0970000000" }],
      },
      listings: [{ id: "listing-1" }],
    });

    expect(picked).toEqual({
      slug: "demo-shop",
      displayName: "Demo Shop",
      logoUrl: "shops/demo",
      verified: true,
      kycTier: 2,
      joinedAt: "2026-01-15T10:00:00Z",
    });
    expect(JSON.stringify(picked)).not.toMatch(/whatsapp|phone|business/i);
  });
});

describe("kycLevelKey", () => {
  it("maps tiers", () => {
    expect(kycLevelKey(null)).toBe("none");
    expect(kycLevelKey(1)).toBe("tier1");
    expect(kycLevelKey(3)).toBe("tier3");
  });
});

afterEach(() => {
  cleanup();
});

describe("VendorVerifyBadge", () => {
  const labels = {
    verified: "Verified",
    unverified: "Unverified",
    verifiedDescription: "Checks passed.",
    unverifiedDescription: "Not verified yet.",
  };

  it("renders icon and text for verified shops", () => {
    render(<VendorVerifyBadge verified labels={labels} />);
    const badge = screen.getByTestId("vendor-verify-badge");
    expect(badge).toHaveAttribute("data-status", "verified");
    expect(badge).toHaveTextContent("Verified");
    expect(badge).toHaveTextContent("Checks passed.");
    expect(badge.querySelector("svg")).toBeTruthy();
  });

  it("renders icon and text for unverified shops", () => {
    render(<VendorVerifyBadge verified={false} labels={labels} />);
    const badge = screen.getByTestId("vendor-verify-badge");
    expect(badge).toHaveAttribute("data-status", "unverified");
    expect(badge).toHaveTextContent("Unverified");
    expect(badge.querySelector("svg")).toBeTruthy();
  });
});
