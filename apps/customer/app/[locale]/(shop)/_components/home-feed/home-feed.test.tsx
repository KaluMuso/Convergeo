// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createTranslator, NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import catalogMessages from "../../../../../../../packages/i18n/messages/en/catalog.json";

import { recordAdEvent, resetAdEventsForTest } from "./ad-events";
import { FeedSectionView } from "./feed-section";
import {
  hideRedundantTrending,
  isRenderableSection,
  localizeHref,
  resolveSectionTitle,
  restrictFeedSections,
  shouldUseAdminFeed,
  type FeedLabels,
  type FeedSection,
} from "./feed-types";
import { buildFeedLabels, HomeFeed } from "./home-feed";

vi.mock("@vergeo/ui/src/media/cloudinary-image-static", () => ({
  CloudinaryImageStatic: ({ alt }: { alt: string }) => <img alt={alt} />,
}));

vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
}));

vi.mock("../../../../../lib/customer-session", () => ({
  getReadyCustomerSession: async () => null,
}));

const fetchFeedPage = vi.fn();
vi.mock("./feed-pages", async () => {
  const actual = await vi.importActual<typeof import("./feed-pages")>("./feed-pages");
  return {
    ...actual,
    fetchFeedPage: (...args: unknown[]) => fetchFeedPage(...args),
  };
});

const t = createTranslator({
  locale: "en",
  messages: { catalog: catalogMessages },
  namespace: "catalog",
}) as unknown as Parameters<typeof buildFeedLabels>[0];

const labels: FeedLabels = buildFeedLabels(t, {
  vendor: "By {vendor}",
  noReviews: "No reviews",
  reviewCount: "({count})",
  quickAdd: "Add",
  wishlist: "Save",
  outOfStock: "Out of stock",
});

function section(overrides: Partial<FeedSection>): FeedSection {
  return {
    id: "s1",
    key: "under_k100",
    section_type: "rule",
    layout: "rail",
    title: null,
    title_key: "home.feed.sections.underK100",
    view_all_href: "/c/all",
    listings: [],
    services: [],
    events: [],
    vendors: [],
    ad: null,
    explanation: null,
    ...overrides,
  };
}

const listing = {
  id: "l1",
  title: "Phone case",
  product_slug: "phone-case",
  vendor_name: "Shop",
  price_ngwee: 8000,
  condition: "new",
  in_stock: true,
  image_public_id: null,
  rating: 0,
  review_count: 0,
  distance_m: null,
};

const ad = {
  placement_id: "11111111-1111-4111-8111-111111111111",
  advertiser_name: "Acme",
  image_public_id: "ads/acme",
  headline: "Acme sale",
  body: null,
  cta_label: null,
  cta_href: "/c/electronics",
  external: false,
  sponsored: true,
};

class FakeObserver {
  static instances: FakeObserver[] = [];
  constructor(public cb: IntersectionObserverCallback) {
    FakeObserver.instances.push(this);
  }
  observe() {}
  disconnect() {}
  trigger() {
    this.cb([{ isIntersecting: true } as IntersectionObserverEntry], this as never);
  }
}

beforeEach(() => {
  FakeObserver.instances = [];
  vi.stubGlobal("IntersectionObserver", FakeObserver);
  resetAdEventsForTest();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchFeedPage.mockReset();
});

describe("feed-types helpers", () => {
  it("resolves admin text before i18n keys", () => {
    expect(resolveSectionTitle(section({}), labels)).toBe("Cheap finds under K100");
    expect(resolveSectionTitle(section({ title: "Custom" }), labels)).toBe("Custom");
    expect(resolveSectionTitle(section({ title_key: "unknown.key" }), labels)).toBeNull();
  });

  it("locale-prefixes internal links and passes external through", () => {
    expect(localizeHref("/c/all", "fr")).toBe("/fr/c/all");
    expect(localizeHref("/en/c/all", "fr")).toBe("/en/c/all");
    expect(localizeHref("https://acme.co.zm", "en")).toBe("https://acme.co.zm");
  });

  it("treats empty sections and creative-less ad slots as non-renderable", () => {
    expect(isRenderableSection(section({}))).toBe(false);
    expect(isRenderableSection(section({ section_type: "ad_slot", layout: "ad" }))).toBe(false);
    expect(isRenderableSection(section({ listings: [listing] }))).toBe(true);
  });
});

describe("FeedSectionView", () => {
  it("renders a listing rail with localized view-all", () => {
    render(
      <FeedSectionView section={section({ listings: [listing] })} locale="en" labels={labels} />,
    );
    expect(screen.getByRole("heading", { name: "Cheap finds under K100" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: labels.viewAll })).toHaveAttribute("href", "/en/c/all");
  });

  it("shows a saved shop cover on the vendor card and none when it has no cover", () => {
    const vendor = {
      id: "v1",
      slug: "vergeo-ltd",
      display_name: "Vergeo Ltd",
      logo_url: null,
      cover_url: "https://res.cloudinary.com/demo/image/upload/vendors/vergeo/cover.jpg",
      preferred_badge: false,
      verified: false,
      landmark: null,
      rating_avg: null,
      rating_count: 0,
      listing_count: 3,
    };
    const { container, rerender } = render(
      <FeedSectionView section={section({ vendors: [vendor] })} locale="en" labels={labels} />,
    );
    const img = container.querySelector("img");
    expect(img?.getAttribute("src")).toContain("c_fill,g_auto");
    expect(img?.getAttribute("srcset")).toContain("360w");

    rerender(
      <FeedSectionView
        section={section({ vendors: [{ ...vendor, cover_url: null }] })}
        locale="en"
        labels={labels}
      />,
    );
    expect(container.querySelector("img")).toBeNull();
  });

  it("marks sponsored placements accessibly and counts impression + click", () => {
    const sendBeacon = vi.fn(() => true);
    vi.stubGlobal("navigator", { ...navigator, sendBeacon, onLine: true });
    vi.useFakeTimers();
    render(
      <FeedSectionView
        section={section({ section_type: "ad_slot", layout: "ad", ad })}
        locale="en"
        labels={labels}
      />,
    );
    const link = screen.getByRole("link", { name: /Sponsored: Acme sale/ });
    expect(link).toHaveAttribute("href", "/en/c/electronics");
    expect(screen.getByText("Sponsored")).toBeInTheDocument();
    act(() => FakeObserver.instances[0]?.trigger());
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link);
    vi.runAllTimers();
    vi.useRealTimers();
    const bodies = sendBeacon.mock.calls.map((call) => (call as unknown[])[0]);
    expect(bodies.every((url) => url === "https://api.test/home/ads/events")).toBe(true);
    expect(sendBeacon).toHaveBeenCalled();
  });

  it("previews an external advert and restores focus on Back or Stay", async () => {
    const url = "https://example.org/sale";
    const outside = { ...ad, external: true, cta_href: url };
    const proto = HTMLDialogElement.prototype;
    Object.defineProperties(proto, {
      showModal: {
        configurable: true,
        value(this: HTMLDialogElement) {
          this.open = true;
        },
      },
      close: {
        configurable: true,
        value(this: HTMLDialogElement) {
          this.open = false;
        },
      },
    });
    try {
      render(
        <NextIntlClientProvider locale="en" messages={{ catalog: catalogMessages }}>
          <FeedSectionView
            section={section({ section_type: "ad_slot", layout: "ad", ad: outside })}
            locale="en"
            labels={labels}
          />
        </NextIntlClientProvider>,
      );
      const trigger = screen.getByRole("link", { name: /Sponsored: Acme sale/ });
      for (const action of ["back", "stay"]) {
        expect(fireEvent.click(trigger)).toBe(false);
        const sheet = await screen.findByRole("dialog", { name: ad.headline });
        expect(sheet).toHaveTextContent(url);
        expect(sheet).toHaveTextContent(ad.advertiser_name);
        expect(sheet.querySelector("iframe")).toBeNull();
        const visit = screen.getByRole("link", { name: "Visit website" });
        expect(visit).toHaveAttribute("href", url);
        expect(visit).toHaveAttribute("target", "_blank");
        expect(visit).toHaveAttribute("rel", "sponsored noopener noreferrer");
        visit.focus();
        if (action === "back") window.history.back();
        else fireEvent.click(screen.getByRole("button", { name: "Stay on Convergeo" }));
        await waitFor(() => expect(sheet).not.toBeInTheDocument());
        expect(trigger).toHaveFocus();
      }
    } finally {
      Reflect.deleteProperty(proto, "showModal");
      Reflect.deleteProperty(proto, "close");
    }
  });

  it("dedupes impressions per placement", () => {
    const sendBeacon = vi.fn(() => true);
    vi.stubGlobal("navigator", { ...navigator, sendBeacon, onLine: true });
    vi.useFakeTimers();
    recordAdEvent("p1", "impression");
    recordAdEvent("p1", "impression");
    vi.runAllTimers();
    vi.useRealTimers();
    expect(sendBeacon).toHaveBeenCalledTimes(1);
  });
});

describe("HomeFeed infinite loading", () => {
  it("loads the next page when the sentinel intersects and shows an end state", async () => {
    fetchFeedPage.mockResolvedValueOnce({
      sections: [
        section({
          id: "s2",
          key: "trending_now",
          title: "Trending",
          listings: [listing],
        }),
      ],
      carousel: [],
      next_cursor: null,
    });
    render(
      <HomeFeed
        page={{
          sections: [section({ listings: [listing] })],
          carousel: [],
          next_cursor: "v1.4",
        }}
        locale="en"
        labels={labels}
      />,
    );
    expect(screen.queryByTestId("home-feed-end")).not.toBeInTheDocument();
    await act(async () => FakeObserver.instances.at(-1)?.trigger());
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Trending" })).toBeInTheDocument(),
    );
    expect(fetchFeedPage).toHaveBeenCalledWith("v1.4", "en", null);
    // Two products in total: too few for an "all caught up" claim.
    expect(screen.queryByTestId("home-feed-end")).not.toBeInTheDocument();
  });

  it("shows the end state once at least 8 products were shown", async () => {
    const many = Array.from({ length: 4 }, (_, i) => ({ ...listing, id: `l-${i}` }));
    fetchFeedPage.mockResolvedValueOnce({
      sections: [
        section({
          id: "s2",
          key: "trending_now",
          title: "Trending",
          listings: many.map((item) => ({ ...item, id: `t-${item.id}` })),
        }),
      ],
      carousel: [],
      next_cursor: null,
    });
    render(
      <HomeFeed
        page={{ sections: [section({ listings: many })], carousel: [], next_cursor: "v1.4" }}
        locale="en"
        labels={labels}
      />,
    );
    await act(async () => FakeObserver.instances.at(-1)?.trigger());
    await waitFor(() => expect(screen.getByTestId("home-feed-end")).toHaveTextContent(labels.end));
  });

  it("offers retry after a failed page load", async () => {
    fetchFeedPage.mockRejectedValueOnce(new Error("boom"));
    render(
      <HomeFeed
        page={{
          sections: [section({ listings: [listing] })],
          carousel: [],
          next_cursor: "v1.4",
        }}
        locale="en"
        labels={labels}
      />,
    );
    await act(async () => FakeObserver.instances.at(-1)?.trigger());
    await waitFor(() => expect(screen.getByText(labels.loadError)).toBeInTheDocument());
    expect(screen.getByRole("button", { name: labels.retry })).toBeInTheDocument();
  });
});

describe("restrictFeedSections", () => {
  const svc = { id: "s1", name: "x" } as unknown as FeedSection["services"][number];
  const evt = { id: "e1", name: "y" } as unknown as FeedSection["events"][number];

  it("drops closed services/events sections and strips them from mixed sections", () => {
    const sections = [
      section({ id: "a", section_type: "services", services: [svc] }),
      section({ id: "b", section_type: "events", events: [evt] }),
      section({ id: "c", section_type: "rule", services: [svc], events: [evt] }),
    ];
    const out = restrictFeedSections(sections, { services: false, events: false });
    expect(out.map((s) => s.id)).toEqual(["c"]);
    expect(out[0]!.services).toEqual([]);
    expect(out[0]!.events).toEqual([]);
    expect(out.every((s) => !isRenderableSection(s))).toBe(true);
  });

  it("keeps open verticals untouched", () => {
    const sections = [section({ id: "a", section_type: "services", services: [svc] })];
    const out = restrictFeedSections(sections, { services: true, events: false });
    expect(out).toHaveLength(1);
    expect(out[0]!.services).toHaveLength(1);
  });
});

describe("shouldUseAdminFeed", () => {
  const svc = { id: "s1", name: "x" } as unknown as FeedSection["services"][number];
  const closed = { services: false, events: false };
  const hiddenOnly = [section({ id: "a", section_type: "services", services: [svc] })];

  it("keeps the feed mounted when the first page is all closed verticals but more pages follow", () => {
    expect(
      shouldUseAdminFeed({ sections: hiddenOnly, carousel: [], next_cursor: "c1" }, closed),
    ).toBe(true);
  });

  it("falls back to the default rails when nothing is visible and there is no next page", () => {
    expect(
      shouldUseAdminFeed({ sections: hiddenOnly, carousel: [], next_cursor: null }, closed),
    ).toBe(false);
    expect(shouldUseAdminFeed({ sections: [], carousel: [], next_cursor: "c1" }, closed)).toBe(
      false,
    );
  });

  it("uses the feed when a visible section exists", () => {
    const visible = [section({ id: "p", section_type: "rule" })];
    const withListing = [{ ...visible[0]!, listings: [{ id: "l1" } as never] }];
    expect(
      shouldUseAdminFeed({ sections: withListing, carousel: [], next_cursor: null }, closed),
    ).toBe(true);
  });
});

describe("hideRedundantTrending", () => {
  const items = (ids: string[]) => ids.map((id) => ({ id }) as never) as FeedSection["listings"];
  const trending = (ids: string[]) =>
    section({
      id: "trend",
      key: "trending",
      title_key: "home.feed.sections.trending",
      listings: items(ids),
    });
  const forYou = (ids: string[]) =>
    section({ id: "fy", key: "for_you", section_type: "for_you", listings: items(ids) });

  it("hides Trending now with fewer than 4 products", () => {
    const out = hideRedundantTrending([trending(["a", "b", "c"])]);
    expect(out).toEqual([]);
  });

  it("keeps Trending now with 4 or more products that are not in For you", () => {
    const out = hideRedundantTrending([forYou(["x", "y"]), trending(["a", "b", "c", "d"])]);
    expect(out.map((s) => s.id)).toEqual(["fy", "trend"]);
  });

  it("hides Trending now when half or more of it repeats For you", () => {
    const out = hideRedundantTrending([forYou(["a", "b", "x"]), trending(["a", "b", "c", "d"])]);
    expect(out.map((s) => s.id)).toEqual(["fy"]);
  });

  it("never touches other sections", () => {
    const rule = section({ id: "r", listings: items(["a"]) });
    expect(hideRedundantTrending([rule])).toEqual([rule]);
  });

  it("hides a Trending now that arrives on a later page and repeats the earlier For you", () => {
    const later = [trending(["a", "b", "c", "d"])];
    expect(hideRedundantTrending(later, ["a", "b", "x"])).toEqual([]);
    expect(hideRedundantTrending(later, ["x", "y"]).map((s) => s.id)).toEqual(["trend"]);
    const out = restrictFeedSections(later, { services: true, events: true }, ["a", "b", "c"]);
    expect(out).toEqual([]);
  });

  it("is applied by restrictFeedSections", () => {
    const out = restrictFeedSections([trending(["a"])], { services: true, events: true });
    expect(out).toEqual([]);
  });
});
