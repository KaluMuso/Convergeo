// @vitest-environment node
import { describe, expect, it, vi } from "vitest";

import aiEn from "../../../packages/i18n/messages/en/ai.json";
import clipsEn from "../../../packages/i18n/messages/en/clips.json";
import {
  CUSTOMER_APP_NAME,
  customerAbsoluteTitleRepeatsAppName,
  customerDocumentTitleRepeatsAppName,
  customerSeoDocumentTitle,
  resolveCustomerDocumentTitle,
} from "../lib/page-title";

vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({
    getAll: () => [],
    get: () => undefined,
  })),
}));

vi.mock("@vergeo/auth/server-client", () => ({
  createServerClient: () => ({
    from: () => ({
      select: () => ({
        eq: () => ({
          maybeSingle: async () => ({ data: { enabled: true } }),
        }),
      }),
    }),
  }),
}));

vi.mock("../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
}));

import { generateMetadata as generateAskMetadata } from "./[locale]/(shop)/ask/page";
import { generateMetadata as generateClipMetadata } from "./[locale]/clips/[id]/page";

const CLIP = {
  id: "clip-1",
  caption: "Fresh tomatoes",
  poster_url: "https://cdn.test/poster.jpg",
  vendor: { display_name: "Mama Chanda" },
};

describe("TASK 57 — customer tab titles without doubled Convergeo", () => {
  it("Ask Vergeo uses an absolute document title (segment is Ask Convergeo)", async () => {
    const segment = aiEn["ai.ask.title"];
    expect(segment).toBe("Ask Convergeo");
    expect(customerDocumentTitleRepeatsAppName(segment)).toBe(true);

    const metadata = await generateAskMetadata({
      params: Promise.resolve({ locale: "en" }),
      searchParams: Promise.resolve({}),
    });
    expect(metadata.title).toEqual(customerSeoDocumentTitle(segment));
    expect(
      customerAbsoluteTitleRepeatsAppName(
        String((metadata.title as { absolute: string }).absolute),
      ),
    ).toBe(false);
  });

  it("single-clip share title uses an absolute document title", async () => {
    const shareTitle = clipsEn.share.title.replace("{vendor}", "Mama Chanda");
    expect(shareTitle).toContain(CUSTOMER_APP_NAME);
    expect(customerDocumentTitleRepeatsAppName(shareTitle)).toBe(true);

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(CLIP), { status: 200 })),
    );

    const metadata = await generateClipMetadata({
      params: Promise.resolve({ locale: "en", id: "clip-1" }),
    });

    expect(metadata.title).toEqual(customerSeoDocumentTitle(shareTitle));
    expect(
      customerAbsoluteTitleRepeatsAppName(
        String((metadata.title as { absolute: string }).absolute),
      ),
    ).toBe(false);

    vi.unstubAllGlobals();
  });

  it("lists other customer metadata segments that would double Convergeo if templated", () => {
    /** Routes already using customerSeoDocumentTitle: marketing meta.*, vendor profile, sell. */
    const wouldDoubleIfTemplatedOnly = [
      { route: "/ask", segment: "Ask Convergeo", fixedIn: "ask/page.tsx" },
      {
        route: "/clips/[id]",
        segment: "{vendor} on Convergeo",
        fixedIn: "clips/[id]/page.tsx",
      },
    ];

    for (const entry of wouldDoubleIfTemplatedOnly) {
      const sample =
        entry.segment === "{vendor} on Convergeo"
          ? clipsEn.share.title.replace("{vendor}", "Sample Vendor")
          : entry.segment;
      expect(customerDocumentTitleRepeatsAppName(sample), entry.route).toBe(true);
    }

    // Home default + layout template: default title is already absolute-style copy.
    expect(resolveCustomerDocumentTitle("Clips", CUSTOMER_APP_NAME)).toBe(
      `Clips | ${CUSTOMER_APP_NAME}`,
    );
    expect(customerDocumentTitleRepeatsAppName("Clips")).toBe(false);
  });
});
