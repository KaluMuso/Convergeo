import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { VendorVerifyBadge } from "./_components/vendor-verify-badge";
import {
  VendorVerifyResultCard,
  type VendorVerifyResultLabels,
} from "./_components/vendor-verify-result-card";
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
        tpin: "1002999888",
        national_id: "NRC-FAKE-000001",
        kyc_document_url: "https://example.test/private/kyc-fake.pdf",
        payout_momo_msisdn: "0970000000",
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
    expect(JSON.stringify(picked)).not.toMatch(
      /whatsapp|phone|business|tpin|national_id|kyc_document|payout|0970|1002999888/i,
    );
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

const resultLabels: VendorVerifyResultLabels = {
  verified: "Verified",
  unverified: "Unverified",
  verifiedDescription: "Checks passed.",
  unverifiedDescription: "Not verified yet.",
  shopName: "Shop handle",
  joined: "Joined",
  kycLevel: "KYC level",
  kycLevels: {
    none: "Not submitted",
    tier1: "Tier 1",
    tier2: "Tier 2",
    tier3: "Tier 3",
  },
  viewShop: "View shop",
};

describe("VendorVerifyResultCard", () => {
  it("does not expose phone, TPIN, ID, KYC documents, or payout details in rendered HTML", () => {
    const { container } = render(
      <VendorVerifyResultCard
        locale="en"
        vendor={{
          slug: "demo-fake-shop",
          displayName: "Demo Fake Shop",
          logoUrl: null,
          verified: true,
          kycTier: 2,
          joinedAt: "2026-01-15T10:00:00Z",
        }}
        labels={resultLabels}
      />,
    );
    const html = container.innerHTML.toLowerCase();
    expect(html).not.toMatch(/tpin|nrc|national.?id|business.?id|tax.?id/);
    expect(html).not.toMatch(/\+260|097\d{7}|msisdn|whatsapp/);
    expect(html).not.toMatch(/kyc.?doc|document.?upload|docviewer|id.?card|passport/);
    expect(html).not.toMatch(/payout|momo.?number|bank.?account|iban|sort.?code/);
  });

  it("renders only public trust fields and never payout, contact, or ID details", () => {
    render(
      <VendorVerifyResultCard
        locale="en"
        vendor={{
          slug: "demo-fake-shop",
          displayName: "Demo Fake Shop",
          logoUrl: null,
          verified: true,
          kycTier: 2,
          joinedAt: "2026-01-15T10:00:00Z",
        }}
        labels={resultLabels}
      />,
    );

    const card = screen.getByTestId("vendor-verify-result");
    expect(card).toHaveTextContent("Demo Fake Shop");
    expect(card).toHaveTextContent("@demo-fake-shop");
    expect(card).toHaveTextContent("Verified");
    expect(card).toHaveTextContent("Tier 2");

    const sensitiveNeedle =
      /tpin|smart invoice|0977111222|\+26099|payout|momo|national.?id|nrc|kyc.?doc|document\.pdf|passport/i;
    expect(card.textContent ?? "").not.toMatch(sensitiveNeedle);
    expect(document.body.querySelector("a[href*='kyc']")).toBeNull();
    expect(document.body.querySelector("img[alt*='KYC']")).toBeNull();
  });
});
