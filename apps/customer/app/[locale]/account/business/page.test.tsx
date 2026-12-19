import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ businessBuyers: false }));

class NotFoundError extends Error {}

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new NotFoundError("NEXT_NOT_FOUND");
  },
}));
vi.mock("next-intl/server", () => ({ setRequestLocale: () => undefined }));
vi.mock("@vergeo/i18n", () => ({ LOCALES: ["en"] }));
vi.mock("../../../../lib/pilot-hide-config", () => ({
  fetchPilotHideConfig: async () => ({
    wishlist: true,
    vendorImports: true,
    businessBuyers: mocks.businessBuyers,
    vendorCollections: true,
    vendorBulkPrice: true,
    adsFlashDeals: true,
    askVergeo: true,
  }),
}));
vi.mock("../_components/account-server", () => ({
  getAccountAccessToken: async () => "token",
  getAccountTranslator: async () => (key: string) => key,
}));
vi.mock("./_components/business-api", () => ({
  createBusinessApiClient: () => ({
    getStatus: async () => ({
      has_application: false,
      status: null,
      eligible: false,
      legal_name: null,
      registration_no: null,
      tpin: null,
      reviewer_notes: null,
    }),
  }),
}));
vi.mock("./_components/business-apply-form", () => ({ BusinessApplyForm: () => null }));

import AccountBusinessPage from "./page";

beforeEach(() => {
  mocks.businessBuyers = false;
});

describe("account business page", () => {
  it("404s while the business_buyers pilot flag is off", async () => {
    await expect(
      AccountBusinessPage({ params: Promise.resolve({ locale: "en" }) }),
    ).rejects.toBeInstanceOf(NotFoundError);
  });

  it("renders when business_buyers is on", async () => {
    mocks.businessBuyers = true;
    const element = await AccountBusinessPage({ params: Promise.resolve({ locale: "en" }) });
    expect(element).toBeTruthy();
  });
});
