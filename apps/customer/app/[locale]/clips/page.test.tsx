import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ flagOn: false }));

class NotFoundError extends Error {}

vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new NotFoundError("NEXT_NOT_FOUND");
  },
}));
vi.mock("next-intl/server", () => ({ setRequestLocale: () => undefined }));
vi.mock("next-intl", () => ({
  NextIntlClientProvider: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("next/headers", () => ({
  cookies: vi.fn().mockResolvedValue({ get: () => undefined }),
}));
vi.mock("@vergeo/auth/server-client", () => ({
  createServerClient: () => ({
    from: () => ({
      select: () => ({
        eq: () => ({
          maybeSingle: async () => ({ data: { enabled: mocks.flagOn } }),
        }),
      }),
    }),
  }),
}));
vi.mock("@vergeo/i18n", () => ({
  loadNamespace: async () => ({}),
  LOCALES: ["en"],
}));
vi.mock("../../../lib/api-base-url", () => ({
  absoluteApiUrl: () => null,
}));
vi.mock("./_components/clips-feed", () => ({ ClipsFeed: () => null }));
vi.mock("./_components/feed-states", () => ({ FeedError: () => null }));

import ClipsPage from "./page";

beforeEach(() => {
  mocks.flagOn = false;
});

describe("clips page", () => {
  it("404s while the clips flag is off", async () => {
    await expect(ClipsPage({ params: Promise.resolve({ locale: "en" }) })).rejects.toBeInstanceOf(
      NotFoundError,
    );
  });

  it("renders when the flag is on", async () => {
    mocks.flagOn = true;
    const element = await ClipsPage({ params: Promise.resolve({ locale: "en" }) });
    expect(element).toBeTruthy();
  });
});
