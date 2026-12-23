import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ eventsLive: false }));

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
  formatK: (n: number) => `K${n / 100}`,
  loadNamespace: async () => ({}),
  LOCALES: ["en"],
}));
vi.mock("@vergeo/ui/src/seo/json-ld", () => ({
  buildCanonicalAlternates: () => ({}),
  buildLocaleCanonical: () => "/en/events",
}));
vi.mock("../../../../lib/storefront-availability", () => ({
  getStorefrontAvailability: async () => ({
    services: false,
    events: mocks.eventsLive,
  }),
}));
vi.mock("../../_components/api-unavailable", () => ({ ApiUnavailablePanel: () => null }));
vi.mock("../../_components/back-to-top", () => ({ BackToTop: () => null }));
vi.mock("../../_components/browse-pager", () => ({
  BrowsePager: () => null,
  parseBrowsePage: () => 1,
  sliceBrowsePage: () => ({ items: [], hasMore: false }),
}));
vi.mock("../../_components/events/date-filter-chips", () => ({ DateFilterChips: () => null }));
vi.mock("../../_components/events/event-grid", () => ({ EventGrid: () => null }));

import EventsPage from "./page";

beforeEach(() => {
  mocks.eventsLive = false;
});

describe("events page", () => {
  it("404s while the events_live flag is off", async () => {
    await expect(
      EventsPage({
        params: Promise.resolve({ locale: "en" }),
        searchParams: Promise.resolve({}),
      }),
    ).rejects.toBeInstanceOf(NotFoundError);
  });

  it("renders when events_live is on", async () => {
    mocks.eventsLive = true;
    const element = await EventsPage({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    expect(element).toBeTruthy();
  });
});
