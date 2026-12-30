import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("next/cache", () => ({
  unstable_noStore: () => {
    throw new Error("unstable_noStore must not run from read helpers on optional sections");
  },
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
  getMessages: vi.fn().mockResolvedValue({}),
}));

vi.mock("next-intl", () => ({
  createTranslator: () => {
    const t = (key: string) => key;
    t.raw = (key: string) => key;
    return t;
  },
}));

vi.mock("@vergeo/i18n", () => ({
  loadNamespace: vi.fn().mockResolvedValue({}),
  LOCALES: ["en"],
  type: {},
}));

vi.mock("@vergeo/ui/src/seo/json-ld", () => ({
  buildCanonicalAlternates: () => ({}),
  buildLocaleCanonical: () => "/en/search",
}));

vi.mock("@vergeo/ui/src/seo/metadata", () => ({
  buildSocialMetadata: () => ({}),
}));

vi.mock("../../../../lib/pilot-hide-config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../../../lib/pilot-hide-config")>();
  return {
    ...actual,
    fetchPilotHideConfig: vi.fn().mockResolvedValue({ askVergeo: true }),
  };
});

vi.mock("../../../../lib/storefront-availability", () => ({
  getStorefrontAvailability: vi.fn().mockResolvedValue({
    services: true,
    events: true,
  }),
}));

vi.mock("../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
  resolveApiBaseUrl: () => "https://api.example.test",
  absoluteApiUrl: (path: string) => `https://api.example.test${path}`,
}));

vi.mock("../_components/merch-data", () => ({
  fetchCategoriesResult: vi.fn().mockResolvedValue({ ok: true, categories: [] }),
}));

vi.mock("../_components/back-to-top", () => ({ BackToTop: () => null }));
vi.mock("../_components/browse-discovery-chips", () => ({
  BrowseDiscoveryChips: () => <div data-testid="browse-discovery" />,
}));
vi.mock("../_components/search/near-me-toggle", () => ({ NearMeToggle: () => null }));
vi.mock("../_components/search/search-input", () => ({
  SearchInput: () => <div data-testid="search-input" />,
}));
vi.mock("../_components/search/recent-searches", () => ({ RecentSearches: () => null }));
vi.mock("../_components/search/search-analytics", () => ({ SearchAnalytics: () => null }));
vi.mock("../_components/search/search-mobile-filter-drawer", () => ({
  SearchMobileFilterDrawer: () => null,
}));
vi.mock("../_components/search/save-search-button", () => ({ SaveSearchButton: () => null }));
vi.mock("../_components/search/search-results-skeleton", () => ({
  SearchResultsSkeleton: () => null,
}));
vi.mock("../_components/search/search-filter-panel", () => ({
  SearchFilterPanel: () => null,
}));
vi.mock("@/components/customer-route-shell", () => ({
  CustomerRouteShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

import { PopularSearches } from "../_components/search/popular-searches";

import SearchPage from "./page";

function connectError(code: string): TypeError {
  const error = new TypeError("fetch failed");
  (error as TypeError & { cause: unknown }).cause = Object.assign(new Error(`connect ${code}`), {
    code,
  });
  return error;
}

beforeEach(() => {
  vi.unstubAllGlobals();
});

describe("search landing page", () => {
  it("builds when the optional popular-searches read fails after both attempts", async () => {
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const href =
        typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (href.includes("/discovery/popular-searches")) {
        return Promise.reject(connectError("ECONNRESET"));
      }
      return Promise.reject(new Error(`unexpected fetch ${href}`));
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      PopularSearches({
        locale: "en",
        className: "mb-6",
        labels: { title: "search.popular.title" },
      }),
    ).resolves.toBeNull();

    await expect(
      SearchPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    ).resolves.toBeTruthy();

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
