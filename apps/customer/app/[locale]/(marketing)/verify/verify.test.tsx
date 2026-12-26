import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VendorVerifyBadge } from "./_components/vendor-verify-badge";
import { VendorVerifyResultCard } from "./_components/vendor-verify-result-card";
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

const poisonedVendorApiPayload = {
  vendor: {
    slug: "demo-shop",
    display_name: "Demo Shop",
    logo_url: "shops/demo",
    verified: true,
    kyc_tier: 2,
    created_at: "2026-01-15T10:00:00Z",
    whatsapp_msisdn: "+260970000000",
    business_id: "secret-business-uuid-9f3a",
    tpin: "999888777",
    vendor_locations: [{ phone: "0971234567", landmark: "Leak Street" }],
  },
  listings: [{ id: "listing-1", payout_momo: "0977654321" }],
};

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

  it("drops non-Cloudinary logo URLs", () => {
    const picked = pickPublicVendorTrust({
      vendor: {
        slug: "demo-shop",
        display_name: "Demo Shop",
        logo_url: 'https://evil.test/x");background:url(javascript:alert(1)',
        verified: false,
        kyc_tier: 0,
        created_at: null,
      },
    });
    expect(picked?.logoUrl).toBeNull();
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

describe("VendorVerifyResultCard", () => {
  const labels = {
    verified: "Verified",
    unverified: "Unverified",
    verifiedDescription: "Checks passed.",
    unverifiedDescription: "Not verified yet.",
    shopName: "Shop name",
    joined: "Joined",
    kycLevel: "Verification level",
    kycLevels: {
      none: "None",
      tier1: "Tier 1",
      tier2: "Tier 2",
      tier3: "Tier 3",
    },
    viewShop: "View shop",
  };

  it("end-to-end: poisoned directory payload yields HTML with no PII or payout fields", () => {
    const vendor = pickPublicVendorTrust(poisonedVendorApiPayload);
    expect(vendor).not.toBeNull();
    const { container } = render(
      <VendorVerifyResultCard
        locale="en"
        vendor={vendor!}
        labels={{
          verified: "Verified",
          unverified: "Unverified",
          verifiedDescription: "Checks passed.",
          unverifiedDescription: "Not verified yet.",
          shopName: "Shop name",
          joined: "Joined",
          kycLevel: "Verification level",
          kycLevels: {
            none: "None",
            tier1: "Tier 1",
            tier2: "Tier 2",
            tier3: "Tier 3",
          },
          viewShop: "View shop",
        }}
      />,
    );
    const html = container.innerHTML;
    expect(html).not.toContain("secret-business-uuid-9f3a");
    expect(html).not.toContain("+260970000000");
    expect(html).not.toContain("0971234567");
    expect(html).not.toContain("0977654321");
    expect(html).not.toContain("999888777");
    expect(html).not.toContain("Leak Street");
    expect(html).not.toMatch(/whatsapp|business_id|payout|tpin/i);
  });

  it("does not expose phone, TPIN, ID, KYC documents, or payout details in rendered HTML", () => {
    const { container } = render(
      <VendorVerifyResultCard
        locale="en"
        vendor={{
          slug: "demo-shop",
          displayName: "Demo Shop",
          logoUrl: "shops/demo",
          verified: true,
          kycTier: 2,
          joinedAt: "2026-01-15T10:00:00Z",
        }}
        labels={labels}
      />,
    );
    const html = container.innerHTML.toLowerCase();
    expect(html).not.toMatch(/tpin|nrc|national.?id|business.?id|tax.?id/);
    expect(html).not.toMatch(/\+260|097\d{7}|phone|msisdn|whatsapp/);
    expect(html).not.toMatch(/kyc.?doc|document.?upload|docviewer|id.?card|passport/);
    expect(html).not.toMatch(/payout|momo.?number|bank.?account|iban|sort.?code/);
  });
});

describe("VendorVerifyResultCard logo", () => {
  it("is sized by its wrapper so it cannot push the shop name off the card", () => {
    render(
      <VendorVerifyResultCard
        locale="en"
        vendor={{
          slug: "demo-shop",
          displayName: "Demo Shop",
          logoUrl: "shops/demo",
          verified: true,
          kycTier: 2,
          joinedAt: "2026-01-15T10:00:00Z",
        }}
        labels={
          { verified: "Verified", kycLevels: { tier2: "Tier 2" } } as React.ComponentProps<
            typeof VendorVerifyResultCard
          >["labels"]
        }
      />,
    );
    const box = document.querySelector("[data-image-stage]");
    expect(box?.parentElement).toHaveClass("size-14", "shrink-0");
  });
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
