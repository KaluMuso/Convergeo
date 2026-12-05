// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { createTranslator, NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../packages/i18n/messages/en/catalog.json";

import {
  hasDefaultHomeContent,
  HomeHeroBand,
  HomeProductRail,
  HomeSellCta,
  HomeServicesRail,
  HomeVendorsRail,
  pickRailDepartments,
  type HomeDefaultData,
} from "./home-default";

import type { CategoryRow } from "./merch-data";
import type { CatalogListing } from "./plp/listing-grid";

// next/dynamic resolves asynchronously; render the real carousel synchronously in tests.
vi.mock("./home-hero-carousel-lazy", async () => await import("./home-hero-carousel"));

vi.mock("@vergeo/ui/src/media/cloudinary-image-static", () => ({
  CloudinaryImageStatic: ({ alt }: { alt: string }) => (
    <img alt={alt} data-testid="cloudinary-image-static" />
  ),
}));

vi.mock("@vergeo/ui/src/media/cloudinary-image", () => ({
  CloudinaryImage: ({
    alt,
    priority,
    publicId,
  }: {
    alt: string;
    priority?: boolean;
    publicId?: string;
  }) => (
    <img
      alt={alt}
      data-testid="cloudinary-image"
      data-priority={priority ? "true" : "false"}
      data-public-id={publicId}
    />
  ),
}));

function mockMatchMedia(matches: Record<string, boolean> = {}) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: matches[query] ?? false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

beforeEach(() => {
  mockMatchMedia();
  HTMLElement.prototype.scrollIntoView = vi.fn();
});

const t = createTranslator({
  locale: "en",
  messages: { catalog: catalogMessages },
  namespace: "catalog",
}) as unknown as (key: string, values?: Record<string, string | number>) => string;

function renderHomeHeroBand(props: {
  locale: string;
  t: (key: string, values?: Record<string, string | number>) => string;
  brandName: string;
}) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ catalog: catalogMessages }} onError={() => {}}>
      <HomeHeroBand {...props} />
    </NextIntlClientProvider>,
  );
}

function makeCategory(overrides: Partial<CategoryRow> = {}): CategoryRow {
  return {
    id: "cat-1",
    name: "Electronics",
    slug: "electronics",
    path: "electronics",
    position: 0,
    parent_id: null,
    prohibited: false,
    ...overrides,
  };
}

function makeListing(overrides: Partial<CatalogListing> = {}): CatalogListing {
  return {
    id: "listing-1",
    title: "itel A70",
    productSlug: "itel-a70",
    vendorName: "Kabwata Electronics",
    priceNgwee: 129900,
    condition: "new",
    inStock: true,
    imagePublicId: null,
    rating: 0,
    reviewCount: 0,
    distanceM: null,
    belowMedian: false,
    deliveryAvailable: false,
    pickupAvailable: false,
    ...overrides,
  };
}

const railLabels = {
  vendor: "Sold by {vendor}",
  noReviews: "No reviews yet",
  reviewCount: "{count} reviews",
  quickAdd: "Quick add",
  wishlist: "Save",
  outOfStock: "Out of stock",
  logistics: {
    nearest: "{distance} away",
    belowMedian: "Below median",
    delivery: "Lusaka delivery",
    pickup: "Pickup available",
  },
};

describe("pickRailDepartments", () => {
  it("takes at most three departments, preserving order", () => {
    const categories = ["a", "b", "c", "d"].map((slug, index) =>
      makeCategory({ id: slug, slug, path: slug, position: index }),
    );
    expect(pickRailDepartments(categories).map((category) => category.id)).toEqual(["a", "b", "c"]);
  });

  it("is empty-safe", () => {
    expect(pickRailDepartments([])).toEqual([]);
  });
});

describe("hasDefaultHomeContent", () => {
  const emptyData: HomeDefaultData = {
    deals: [],
    newest: [],
    departmentRails: [],
    services: [],
    topVendors: [],
  };

  it("is false with no categories and no listings (welcome fallback)", () => {
    expect(hasDefaultHomeContent([], emptyData)).toBe(false);
  });

  it("is true when categories exist even with an empty catalog", () => {
    expect(hasDefaultHomeContent([makeCategory()], emptyData)).toBe(true);
  });

  it("is true when the new-listings rail has data", () => {
    expect(
      hasDefaultHomeContent([], {
        deals: [],
        newest: [makeListing()],
        departmentRails: [],
        services: [],
        topVendors: [],
      }),
    ).toBe(true);
  });

  it("is true when only a department rail has data", () => {
    expect(
      hasDefaultHomeContent([], {
        deals: [],
        newest: [],
        departmentRails: [{ category: makeCategory(), listings: [makeListing()] }],
        services: [],
        topVendors: [],
      }),
    ).toBe(true);
  });
});

describe("HomeProductRail", () => {
  it("renders nothing for an empty rail (no broken section)", () => {
    const { container } = render(
      <HomeProductRail
        id="home-rail-new"
        title="New on Vergeo5"
        viewAllHref="/en/c/all"
        viewAllLabel="View all"
        listings={[]}
        locale="en"
        labels={railLabels}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("renders heading, view-all link and product cards when populated", () => {
    render(
      <HomeProductRail
        id="home-rail-new"
        title="New on Vergeo5"
        viewAllHref="/en/c/all"
        viewAllLabel="View all"
        listings={[makeListing()]}
        locale="en"
        labels={railLabels}
      />,
    );
    expect(screen.getByRole("heading", { name: "New on Vergeo5" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View all" })).toHaveAttribute("href", "/en/c/all");
    expect(screen.getByTestId("product-card")).toBeInTheDocument();
  });
});

describe("HomeHeroBand", () => {
  it("renders brand-first carousel hero with CTAs and no escrow pill row", () => {
    renderHomeHeroBand({ locale: "en", t, brandName: "Vergeo5" });
    expect(screen.getByTestId("home-hero-band")).toBeInTheDocument();
    expect(screen.getByTestId("hero-carousel")).toHaveAttribute("role", "region");
    expect(screen.getByTestId("hero-carousel")).toHaveAttribute("aria-roledescription", "carousel");
    expect(screen.getByTestId("home-hero-brand")).toHaveTextContent("Vergeo5");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /Shop products, services, and events/i,
    );
    expect(screen.getByTestId("hero-carousel-slide-0").querySelector("img")).not.toBeNull();
    expect(screen.queryByText("You pay")).not.toBeInTheDocument();
    expect(screen.queryByText("Held by Vergeo5")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start browsing" })).toHaveAttribute(
      "href",
      "/en/search",
    );
    expect(screen.getByRole("link", { name: "Sell on Vergeo5" })).toHaveAttribute(
      "href",
      "/en/sell",
    );
  });

  it("leads with the brand illustration and curated Cloudinary slides after it", () => {
    vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "convergeo");
    renderHomeHeroBand({ locale: "en", t, brandName: "Vergeo5" });
    const slide1 = screen.getByTestId("hero-carousel-slide-0");
    const illustration = slide1.querySelector("img");
    expect(illustration?.getAttribute("src")).toContain("marketplace-1280.webp");
    const images = screen.getAllByTestId("cloudinary-image");
    expect(images[0]).toHaveAttribute("data-public-id", "demo/categories/chitenge-fabric");
    expect(images.every((image) => image.getAttribute("data-priority") === "false")).toBe(true);
    vi.unstubAllEnvs();
  });

  it("uses the CI perf fixture on slide 1 when the perf harness is active", () => {
    vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "demo");
    vi.stubEnv("NEXT_PUBLIC_CI_PERF_HARNESS", "1");
    vi.stubEnv("NEXT_PUBLIC_DEPLOYMENT_PLANE", "preview");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "http://localhost:3000");
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://10.0.0.1:8000");
    renderHomeHeroBand({ locale: "en", t, brandName: "Vergeo5" });
    expect(
      screen.getByTestId("hero-carousel-slide-0").querySelector('[data-testid="cloudinary-image"]'),
    ).toHaveAttribute("data-public-id", "ci-perf/smartphone-x1");
    vi.unstubAllEnvs();
  });

  it("falls back to the illustration on every slide when Cloudinary is not configured", () => {
    vi.stubEnv("NEXT_PUBLIC_CLOUDINARY_CLOUD_NAME", "");
    renderHomeHeroBand({ locale: "en", t, brandName: "Vergeo5" });
    expect(screen.queryAllByTestId("cloudinary-image")).toHaveLength(0);
    expect(
      screen.getByTestId("hero-carousel-slide-1").querySelector("img")?.getAttribute("src"),
    ).toContain("marketplace-1280.webp");
    vi.unstubAllEnvs();
  });

  it("styles both CTAs with panel tokens so they stay legible on the dark scrim", () => {
    renderHomeHeroBand({ locale: "en", t, brandName: "Vergeo5" });
    const sell = screen.getByRole("link", { name: "Sell on Vergeo5" });
    expect(sell.className).toContain("text-panel-text");
    expect(sell.className).not.toMatch(/(^|\s)text-text(\s|$)/);
    expect(screen.getByRole("link", { name: "Start browsing" }).className).toContain(
      "bg-panel-text",
    );
  });
});

describe("HomeSellCta", () => {
  it("links to the sell page", () => {
    render(<HomeSellCta locale="en" t={t} />);
    expect(screen.getByRole("heading", { name: "Want to sell on Vergeo5?" })).toBeInTheDocument();
    expect(screen.getByText(/Create a seller account/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See how selling works" })).toHaveAttribute(
      "href",
      "/en/sell",
    );
  });
});

const servicesRailLabels = {
  provider: "By {provider}",
  fromPrice: "From",
  noReviews: "New provider",
  view: "View service",
};

const vendorsRailLabels = {
  listings: "Products",
  reviews: "Reviews",
  rating: "{rating} ({count})",
  noReviews: "New",
  preferred: "Preferred",
  verified: "Verified",
  location: "Zambia",
  view: "Visit store",
  coverPlaceholder: "Shop cover not set",
  trustLabels: {
    trust: {
      self_listed: "Self-listed",
      id_verified: "ID verified",
      sector_verified: "Sector verified",
      preferred: "Preferred vendor",
    },
    tiers: {
      bronze: "Bronze",
      silver: "Silver",
      gold: "Gold",
      platinum: "Platinum",
    },
    tierPerks: {
      bronze: "Basic listing",
      silver: "Standard listing + analytics",
      gold: "Featured listing + sales reports",
      platinum: "Priority listing + analytics + B2B portal",
    },
    tierStripAria: "Vendor subscription tier",
  },
};

describe("HomeServicesRail", () => {
  it("renders nothing for an empty rail", () => {
    const { container } = render(
      <HomeServicesRail
        id="home-rail-services"
        title="Services near you"
        viewAllHref="/en/services"
        viewAllLabel="View all"
        services={[]}
        locale="en"
        labels={servicesRailLabels}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("renders a service card and view-all link when populated", () => {
    render(
      <HomeServicesRail
        id="home-rail-services"
        title="Services near you"
        viewAllHref="/en/services"
        viewAllLabel="View all"
        services={[
          {
            id: "s1",
            slug: "deep-clean",
            title: "Deep clean",
            providerName: "SparkleCo",
            fromNgwee: 50000,
            imagePublicId: null,
          },
        ]}
        locale="en"
        labels={servicesRailLabels}
      />,
    );
    expect(screen.getByRole("heading", { name: "Services near you" })).toBeInTheDocument();
    expect(screen.getByTestId("service-card")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View all" })).toHaveAttribute("href", "/en/services");
  });
});

describe("HomeVendorsRail", () => {
  it("renders nothing for an empty rail", () => {
    const { container } = render(
      <HomeVendorsRail
        id="home-rail-vendors"
        title="Top vendors"
        viewAllHref="/en/directory"
        viewAllLabel="View all"
        vendors={[]}
        locale="en"
        labels={vendorsRailLabels}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("renders a vendor card when populated", () => {
    render(
      <HomeVendorsRail
        id="home-rail-vendors"
        title="Top vendors"
        viewAllHref="/en/directory"
        viewAllLabel="View all"
        vendors={[
          {
            id: "v1",
            slug: "kabwata",
            displayName: "Kabwata Electronics",
            logoUrl: null,
            coverUrl: null,
            preferredBadge: true,
            kycTier: 2,
            commercialTier: "gold",
            verified: true,
            landmark: "Lusaka",
            categories: ["electronics"],
            ratingAvg: 4.6,
            ratingCount: 12,
            listingCount: 30,
          },
        ]}
        locale="en"
        labels={vendorsRailLabels}
      />,
    );
    expect(screen.getByRole("heading", { name: "Top vendors" })).toBeInTheDocument();
    expect(screen.getByTestId("vendor-card")).toBeInTheDocument();
    expect(screen.getByTestId("vendor-shop-cover-placeholder")).toBeInTheDocument();
  });

  it("renders the shop banner when coverUrl is set", () => {
    render(
      <HomeVendorsRail
        id="home-rail-vendors"
        title="Top vendors"
        viewAllHref="/en/directory"
        viewAllLabel="View all"
        vendors={[
          {
            id: "v2",
            slug: "fashion-hub",
            displayName: "Fashion Hub",
            logoUrl: null,
            coverUrl: "https://cdn.example.com/store-banner.jpg",
            preferredBadge: false,
            kycTier: 1,
            commercialTier: null,
            verified: false,
            landmark: null,
            categories: [],
            ratingAvg: null,
            ratingCount: 0,
            listingCount: 5,
          },
        ]}
        locale="en"
        labels={vendorsRailLabels}
      />,
    );
    const img = screen.getByRole("presentation", { hidden: true });
    expect(img).toHaveAttribute("src", "https://cdn.example.com/store-banner.jpg");
    expect(screen.queryByTestId("vendor-shop-cover-placeholder")).not.toBeInTheDocument();
  });
});
