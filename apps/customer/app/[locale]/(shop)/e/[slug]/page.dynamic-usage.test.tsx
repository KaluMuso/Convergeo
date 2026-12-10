import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const { fetchEventDetailMock } = vi.hoisted(() => ({
  fetchEventDetailMock: vi.fn(),
}));

vi.mock("../../_components/detail-fetch/fetch-event", () => ({
  fetchEventDetail: fetchEventDetailMock,
}));

vi.mock("@vergeo/i18n", () => ({
  formatK: (value: number) => `K${value / 100}`,
  loadNamespace: vi.fn().mockResolvedValue({}),
  LOCALES: ["en"],
}));

vi.mock("next-intl", () => ({
  createTranslator: () => (key: string) => key,
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({ events: {} }),
  setRequestLocale: vi.fn(),
}));

const cookiesMock = vi.fn().mockResolvedValue({
  get: () => undefined,
});

vi.mock("next/headers", () => ({
  cookies: (...args: unknown[]) => cookiesMock(...args),
}));

vi.mock("next/dynamic", () => ({
  default: () => () => null,
}));

vi.mock("../../_components/pilot-coming-soon", () => ({
  isPilotAreaLive: vi.fn().mockResolvedValue(false),
  PilotComingSoon: () => <div data-testid="events-coming-soon" />,
}));

vi.mock("../../_components/elsewhere/other-shops-rail", () => ({
  OtherShopsRail: async () => null,
}));

import {
  assertSegmentAllowsRequestCookies,
  DYNAMIC_SERVER_USAGE,
  DynamicServerUsageError,
} from "./_lib/static-segment-cookie-conflict";
import * as eventPageSegment from "./page";
import EventDetailPage, { generateMetadata } from "./page";

const stagingShapedEvent = {
  id: "e10000000-0000-4000-8000-00000000fake",
  slug: "fake-qa-event-launch-expo",
  title: "Fake QA launch expo",
  description: null,
  venue: "Fake QA expo hall",
  lat: -15.4067,
  lng: 28.2871,
  landmark: "Opposite fake QA gate",
  images: [] as string[],
  instances: [
    {
      id: "e20000000-0000-4000-8000-00000000fake",
      starts_at: "2030-06-19T17:00:00Z",
      ends_at: "2030-06-19T21:00:00Z",
      capacity: 200,
      spots_sold: 0,
      spots_remaining: 200,
      is_sold_out: false,
    },
  ],
  ticket_types: [
    {
      id: "e30000000-0000-4000-8000-00000000fake",
      kind: "fixed" as const,
      name: "Fake general admission",
      price_ngwee: 15000,
      qty_cap: 200,
      tickets_sold: 0,
      is_sold_out: false,
      is_free: false,
      attendee_named: false,
      early_bird_price_ngwee: null,
      early_bird_until: null,
      tiers: [],
      perks: null,
    },
  ],
  min_price_ngwee: 15000,
  is_free: false,
  is_sold_out: false,
  platform_fee_payer: "organiser" as const,
  platform_fee_bps: 500,
  visibility: "public" as const,
  refund_policy_key: null,
  organiser: {
    id: "b10000000-0000-4000-8000-00000000fake",
    slug: "fake-qa-vendor-apr",
    display_name: "Fake QA vendor",
    preferred_badge: false,
    landmark: null,
    logo_url: null,
    description: null,
  },
};

function exportedSegmentPolicy() {
  return {
    revalidate: (eventPageSegment as { revalidate?: number }).revalidate,
    dynamic: eventPageSegment.dynamic,
  };
}

describe("Event detail cookies() under production ISR shell (#1358)", () => {
  it("surfaces DYNAMIC_SERVER_USAGE when segment revalidate matched pre-fix exports", async () => {
    await expect(
      assertSegmentAllowsRequestCookies({ revalidate: 300 }, async () => {
        await cookiesMock();
      }),
    ).rejects.toBeInstanceOf(DynamicServerUsageError);

    await expect(
      assertSegmentAllowsRequestCookies({ revalidate: 300 }, async () => {
        await cookiesMock();
      }),
    ).rejects.toMatchObject({ digest: DYNAMIC_SERVER_USAGE });
  });

  it("allows cookie access when the route exports force-dynamic (fix)", async () => {
    const policy = exportedSegmentPolicy();
    expect(policy.dynamic).toBe("force-dynamic");
    expect(policy.revalidate).toBeUndefined();

    fetchEventDetailMock.mockResolvedValue({
      kind: "event",
      data: stagingShapedEvent,
    });

    await expect(
      assertSegmentAllowsRequestCookies(policy, async () => {
        await EventDetailPage({
          params: Promise.resolve({ locale: "en", slug: stagingShapedEvent.slug }),
          searchParams: Promise.resolve({}),
        });
      }),
    ).resolves.not.toThrow();

    expect(cookiesMock).toHaveBeenCalled();
  });

  it("generateMetadata reads cookies without static ISR conflict", async () => {
    fetchEventDetailMock.mockResolvedValue({ kind: "not_found" });

    await expect(
      assertSegmentAllowsRequestCookies(exportedSegmentPolicy(), async () => {
        await generateMetadata({
          params: Promise.resolve({ locale: "en", slug: "any-slug" }),
          searchParams: Promise.resolve({}),
        });
      }),
    ).resolves.not.toThrow();
  });

  it("renders staging-shaped payload after cookies() access", async () => {
    fetchEventDetailMock.mockResolvedValue({
      kind: "event",
      data: stagingShapedEvent,
    });

    const element = await EventDetailPage({
      params: Promise.resolve({ locale: "en", slug: stagingShapedEvent.slug }),
      searchParams: Promise.resolve({}),
    });
    expect(() => render(element)).not.toThrow();
  });
});
