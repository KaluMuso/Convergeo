import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ servicesLive: false }));

class NotFoundError extends Error {}

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new NotFoundError("NEXT_NOT_FOUND");
  },
}));
vi.mock("next-intl/server", () => ({
  setRequestLocale: () => undefined,
  getMessages: vi.fn().mockResolvedValue({}),
}));
vi.mock("next-intl", () => ({
  createTranslator: () => (key: string) => key,
}));
vi.mock("@vergeo/i18n", () => ({
  loadNamespace: async () => ({}),
  LOCALES: ["en"],
}));
vi.mock("@vergeo/ui/src/seo/json-ld", () => ({
  buildCanonicalAlternates: () => ({}),
  buildLocaleCanonical: () => "/en/services",
}));
vi.mock("../../../../lib/storefront-availability", () => ({
  getStorefrontAvailability: async () => ({
    services: mocks.servicesLive,
    events: false,
  }),
}));
vi.mock("../../_components/api-unavailable", () => ({ ApiUnavailablePanel: () => null }));
vi.mock("../../_components/back-to-top", () => ({ BackToTop: () => null }));
vi.mock("../../_components/browse-pager", () => ({
  BrowsePager: () => null,
  parseBrowsePage: () => 1,
  sliceBrowsePage: () => ({ items: [], hasMore: false }),
}));
vi.mock("./_components/service-grid", () => ({ ServiceGrid: () => null }));
vi.mock("./_components/vertical-filter-chips", () => ({ VerticalFilterChips: () => null }));

import ServicesPage from "./page";

beforeEach(() => {
  mocks.servicesLive = false;
});

describe("services page", () => {
  it("404s while the services_live flag is off", async () => {
    await expect(
      ServicesPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    ).rejects.toBeInstanceOf(NotFoundError);
  });

  it("renders when services_live is on", async () => {
    mocks.servicesLive = true;
    const element = await ServicesPage({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    expect(element).toBeTruthy();
  });
});
