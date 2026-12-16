import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import "@testing-library/jest-dom/vitest";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Unknown slug → handled 404. Staging-shaped payload must render without throw.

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

import EventDetailPage, { generateMetadata } from "./page";
import * as eventPageSegment from "./page";

/** Obvious fake fixture — shape mirrors staging `stg-rv-*-launch-expo` API JSON. */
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

const unknownSlug = "calendar-invite-ghost-event";
const unknownSlugPageProps = {
  params: Promise.resolve({ locale: "en", slug: unknownSlug }),
  searchParams: Promise.resolve({}),
};
const stagingSlugPageProps = {
  params: Promise.resolve({ locale: "en", slug: stagingShapedEvent.slug }),
  searchParams: Promise.resolve({}),
};

describe("Event detail segment runtime (#1358)", () => {
  it("exports force-dynamic and does not export segment revalidate (ISR + cookies() → 500)", () => {
    expect(eventPageSegment.dynamic).toBe("force-dynamic");
    expect((eventPageSegment as { revalidate?: number }).revalidate).toBeUndefined();

    const pagePath = path.join(path.dirname(fileURLToPath(import.meta.url)), "page.tsx");
    const source = readFileSync(pagePath, "utf8");
    expect(source).toContain('export const dynamic = "force-dynamic"');
    expect(source).not.toMatch(/export\s+const\s+revalidate\s*=/);
  });

  it("generateMetadata and the page handler call cookies() without throwing", async () => {
    fetchEventDetailMock.mockResolvedValue({ kind: "not_found" });
    cookiesMock.mockClear();

    await expect(
      generateMetadata({
        params: Promise.resolve({ locale: "en", slug: unknownSlug }),
        searchParams: Promise.resolve({}),
      }),
    ).resolves.toBeDefined();
    expect(cookiesMock).toHaveBeenCalled();

    fetchEventDetailMock.mockResolvedValue({
      kind: "event",
      data: stagingShapedEvent,
    });
    cookiesMock.mockClear();
    await expect(EventDetailPage(stagingSlugPageProps)).resolves.toEqual(
      expect.objectContaining({ type: expect.anything() }),
    );
    expect(cookiesMock).toHaveBeenCalled();
  });
});

describe("EventDetailPage unknown slug", () => {
  it("bails out with Next.js 404 for /en/e/<unknown>", async () => {
    fetchEventDetailMock.mockResolvedValue({ kind: "not_found" });

    await expect(EventDetailPage(unknownSlugPageProps)).rejects.toThrow(
      /NEXT_HTTP_ERROR_FALLBACK;404|NEXT_NOT_FOUND/,
    );
    expect(fetchEventDetailMock).toHaveBeenCalledWith(
      unknownSlug,
      expect.objectContaining({ privateGate: false, accessProof: null }),
    );
  });

  it("renders staging-shaped event payload without throwing", async () => {
    fetchEventDetailMock.mockResolvedValue({
      kind: "event",
      data: stagingShapedEvent,
    });
    const element = await EventDetailPage(stagingSlugPageProps);
    const { getByRole } = render(element);
    expect(getByRole("heading", { level: 1 })).toHaveTextContent(stagingShapedEvent.title);
  });
});
