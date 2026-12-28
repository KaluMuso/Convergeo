// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { prerender } from "react-dom/static";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const gates = vi.hoisted(() => ({
  services: false,
  events: false,
  businessBuyers: false,
}));

const loadHomeDefaultDataMock = vi.hoisted(() => vi.fn());
const loadHomeMerchDataMock = vi.hoisted(() => vi.fn());
const planHomeLayoutMock = vi.hoisted(() => vi.fn());

const DEFAULT_PLAN = {
  mode: "default" as const,
  campaignSectionKeys: ["events_row" as const],
  useCampaignHero: false,
  useDefaultHero: true,
  showCategoryGrid: false,
  showDefaultRails: true,
  showSellCta: false,
};

const DEFAULT_HOME_DATA = {
  deals: [],
  newest: [
    {
      id: "listing-1",
      title: "Solar lamp",
      productSlug: "solar-lamp",
      vendorName: "Kabwata Solar",
      vendorSlug: "kabwata-solar",
      priceNgwee: 89_900,
      condition: "new" as const,
      inStock: true,
      imagePublicId: null,
    },
  ],
  departmentRails: [],
  services: [
    {
      id: "svc-1",
      slug: "party-catering",
      title: "Party catering",
      providerName: "Mama Chanda",
      imagePublicId: null,
      fromNgwee: 150_000,
    },
  ],
  topVendors: [
    {
      slug: "kabwata-solar",
      displayName: "Kabwata Solar",
      logoUrl: null,
      preferredBadge: false,
      kycTier: 2,
      commercialTier: null,
      verified: true,
      landmark: "Kabwata",
      categories: ["electronics"],
      ratingAvg: 4.5,
      ratingCount: 12,
      listingCount: 3,
    },
  ],
};

function hrefsInMarkup(html: string, pattern: RegExp): string[] {
  const hrefs = [...html.matchAll(/href="([^"]+)"/g)].map((match) => match[1] ?? "");
  return hrefs.filter((href) => pattern.test(href));
}

vi.mock("@vergeo/i18n", () => ({
  DEFAULT_LOCALE: "en",
  LOCALES: ["en", "bem", "nya", "fr", "zh"],
  loadNamespace: vi.fn().mockResolvedValue({}),
}));

vi.mock("@vergeo/ui/src/seo/json-ld", () => ({
  buildAbsoluteUrl: vi.fn(() => "https://vergeo5.com/en"),
  buildCanonicalAlternates: vi.fn(() => ({})),
  buildLocaleCanonical: vi.fn(() => "/en"),
  buildOrganizationJsonLd: vi.fn(() => ({})),
  buildSearchActionUrlTemplate: vi.fn(() => "https://vergeo5.com/en/search?q={search_term_string}"),
  buildWebSiteJsonLd: vi.fn(() => ({})),
  JsonLdScript: () => null,
}));

vi.mock("next-intl", () => ({
  createTranslator: () => {
    const t = (key: string) => key;
    t.raw = (key: string) => key;
    return t;
  },
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({ common: { app: { name: "Convergeo" } } }),
  setRequestLocale: vi.fn(),
}));

vi.mock("../../../lib/pilot-hide-config", () => ({
  fetchPilotHideConfig: vi.fn(async () => ({
    wishlist: true,
    vendorImports: true,
    businessBuyers: gates.businessBuyers,
    vendorCollections: true,
    vendorBulkPrice: true,
    adsFlashDeals: true,
    askVergeo: true,
  })),
}));

vi.mock("../../../lib/storefront-availability", () => ({
  getStorefrontAvailability: vi.fn(async () => ({
    services: gates.services,
    events: gates.events,
  })),
}));

vi.mock("./_components/banner-row", () => ({ BannerRow: () => null }));
vi.mock("./_components/category-grid", () => ({ CategoryGrid: () => null }));
vi.mock("./_components/directory/product-count", () => ({
  productCountTemplates: () => ({ one: "{count} listing", other: "{count} listings" }),
}));
vi.mock("./_components/directory/vendor-ladder-labels", () => ({
  buildVendorLadderLabels: vi.fn(() => ({})),
}));
vi.mock("./_components/events-row", () => ({
  EventsRow: () => (
    <section data-testid="home-events-row">
      <a href="/en/events">home.events.viewAll</a>
      <a href="/en/e/sample-event">Sample event</a>
    </section>
  ),
}));
vi.mock("./_components/featured-collections", () => ({ FeaturedCollections: () => null }));
vi.mock("./_components/flash-deal", () => ({ FlashDeal: () => null }));
vi.mock("./_components/hero", () => ({ HomeHero: () => null }));
vi.mock("./_components/home/lazy-home-extras", () => ({
  LazyHomeBackToTop: () => null,
  LazyHomeRecentlyViewedRail: () => null,
}));
vi.mock("./_components/home-default", () => ({
  HomeHeroBand: () => <div data-testid="home-hero-band" />,
  HomeProductRail: () => null,
  HomeSellCta: () => null,
  HomeServicesRail: () => (
    <section data-testid="home-rail-services">
      <a href="/en/services">home.rails.viewAll</a>
      <a href="/en/s/party-catering">Party catering</a>
    </section>
  ),
  HomeVendorsRail: () => null,
  loadHomeDefaultData: loadHomeDefaultDataMock,
}));
vi.mock("./_components/home-empty-rails", () => ({ HomeEmptyRails: () => null }));
vi.mock("./_components/home-feed/home-feed", () => ({
  buildFeedLabels: vi.fn(() => ({})),
  HomeFeed: () => null,
  loadHomeFeedFirstPage: vi.fn(async () => ({
    sections: [],
    carousel: [],
    next_cursor: null,
  })),
}));
vi.mock("./_components/home-feed/home-stream", () => ({
  HomeListingStream: () => null,
  listingIdsOf: vi.fn(() => []),
  loadHomeStreamFirstPage: vi.fn(async () => ({ status: "error" as const })),
}));
vi.mock("./_components/home-layout", () => ({
  planHomeLayout: planHomeLayoutMock,
}));
vi.mock("./_components/home-mobile-footer", () => ({ HomeMobileFooter: () => null }));
vi.mock("./_components/home-rail-fallback", () => ({ HomeRailFallback: () => null }));
vi.mock("./_components/home-trust-strip", () => ({ HomeTrustStrip: () => null }));
vi.mock("./_components/merch-preview-banner", () => ({ MerchPreviewBanner: () => null }));
vi.mock("./_components/offers/offer-badge", () => ({
  buildOfferBadgeLabels: vi.fn(() => ({})),
}));
vi.mock("./_components/plp/delivery-labels", () => ({
  catalogMadeToOrderLabels: vi.fn(() => ({})),
}));
vi.mock("./_components/merch-data", () => ({
  loadHomeMerchData: loadHomeMerchDataMock,
  pickSlot: vi.fn(() => null),
}));

import ShopHomePage from "./home-page";

async function streamToString(stream: ReadableStream<Uint8Array>): Promise<string> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let html = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    html += decoder.decode(value, { stream: true });
  }
  return html;
}

async function homeMarkup() {
  const tree = await ShopHomePage({
    params: Promise.resolve({ locale: "en" }),
    searchParams: Promise.resolve({}),
  });
  const { prelude } = await prerender(tree);
  return streamToString(prelude);
}

beforeEach(() => {
  gates.services = false;
  gates.events = false;
  gates.businessBuyers = false;
  planHomeLayoutMock.mockReturnValue(DEFAULT_PLAN);
  loadHomeDefaultDataMock.mockResolvedValue(DEFAULT_HOME_DATA);
  loadHomeMerchDataMock.mockResolvedValue({
    slots: [],
    categories: [
      {
        id: "cat-1",
        name: "Electronics",
        slug: "electronics",
        path: "electronics",
        position: 0,
        parent_id: null,
        prohibited: false,
        has_listings: true,
      },
    ],
    allCategories: [],
    isPreviewMode: false,
  });
});

afterEach(() => {
  cleanup();
});

describe("ShopHomePage gated sections (#1735)", () => {
  const servicesHref = /\/en\/(services|s\/)/;
  const eventsHref = /\/en\/(events|e\/)/;
  const wholesaleHref = /\/en\/account\/business/;

  it("still paints the default hero band so these assertions are not vacuous", async () => {
    const html = await homeMarkup();
    expect(html).toContain('data-testid="home-hero-band"');
  });

  describe("services_live (storefront availability.services)", () => {
    it("hides the services rail and every services link while the switch is off", async () => {
      const html = await homeMarkup();
      expect(html).not.toContain('data-testid="home-rail-services"');
      expect(hrefsInMarkup(html, servicesHref)).toEqual([]);
    });

    it("shows the services rail once services_live is on", async () => {
      gates.services = true;
      const html = await homeMarkup();
      expect(html).toContain('data-testid="home-rail-services"');
      expect(hrefsInMarkup(html, servicesHref).length).toBeGreaterThan(0);
    });
  });

  describe("events_live (storefront availability.events)", () => {
    it("hides the events row and every events link while the switch is off", async () => {
      const html = await homeMarkup();
      expect(html).not.toContain('data-testid="home-events-row"');
      expect(hrefsInMarkup(html, eventsHref)).toEqual([]);
    });

    it("shows the events row once events_live is on", async () => {
      gates.events = true;
      const html = await homeMarkup();
      expect(html).toContain('data-testid="home-events-row"');
      expect(hrefsInMarkup(html, eventsHref).length).toBeGreaterThan(0);
    });
  });

  describe("business_buyers (pilot-hide businessBuyers)", () => {
    it("hides the wholesale rail and business-account links while the switch is off", async () => {
      const html = await homeMarkup();
      expect(html).not.toContain('data-testid="home-wholesale-rail"');
      expect(hrefsInMarkup(html, wholesaleHref)).toEqual([]);
    });

    it("shows the wholesale rail once business_buyers is on", async () => {
      gates.businessBuyers = true;
      const html = await homeMarkup();
      expect(html).toContain('data-testid="home-wholesale-rail"');
      expect(hrefsInMarkup(html, wholesaleHref).length).toBeGreaterThan(0);
    });
  });
});
