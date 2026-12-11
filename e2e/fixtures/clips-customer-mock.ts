import { path } from "./env";

import type { Page, Route } from "@playwright/test";

/**
 * Customer Clips (`clips_customer` in task specs): the app reads the `clips`
 * row in `feature_flags` (F-V1). These helpers mock that gate and the feed for
 * browser-side fetches; SSR still needs the flag on the target (set `E2E_CLIPS=1`
 * on staging) for `/clips` document routes.
 */

export const CLIPS_CUSTOMER_FLAG = "clips";

const CLIP_ID = "e2e00000-0000-4000-8000-0000000000c1";
const LISTING_ID = "e2e00000-0000-4000-8000-0000000000l1";

function json(route: Route, body: unknown, status = 200): Promise<void> {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

export type ClipsCustomerMockOptions = {
  /** Pilot allowlist: when false, the feed is empty (eligible vendors only). */
  pilotEligible?: boolean;
};

export async function installClipsCustomerFlagMock(
  page: Page,
  enabled: boolean,
): Promise<void> {
  await page.route("**/feature_flags**", async (route) => {
    const request = route.request();
    if (request.method() !== "GET") return route.fallback();
    await json(route, [
      { flag: CLIPS_CUSTOMER_FLAG, enabled },
      { flag: "clips_comments", enabled: false },
    ]);
  });
}

export async function installClipsFeedMock(
  page: Page,
  options: ClipsCustomerMockOptions = {},
): Promise<void> {
  const eligible = options.pilotEligible !== false;
  const items = eligible
    ? [
        {
          id: CLIP_ID,
          vendor_id: "e2e00000-0000-4000-8000-0000000000v1",
          vendor_name: "E2E pilot vendor",
          vendor_slug: "e2e-vendor",
          caption: "E2E staging clip",
          poster_url: "https://res.cloudinary.com/demo/image/upload/sample.jpg",
          playback_url: "https://res.cloudinary.com/demo/video/upload/dog.mp4",
          duration_s: 12,
          size_bytes: 400_000,
          like_count: 0,
          comment_count: 0,
          products: [
            {
              listing_id: LISTING_ID,
              title: "E2E linked listing",
              price_ngwee: 25_000,
              in_stock: true,
            },
          ],
        },
      ]
    : [];

  await page.route("**/clips/feed**", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await json(route, { items, next_cursor: null });
  });
}

export function clipsCustomerEntryPaths(locale = "en") {
  return {
    feed: path("/clips"),
    vendorClip: `/${locale}/clips/${CLIP_ID}`,
    storefrontClipsTestId: "bh-clips",
  };
}

/** Vendor clip compose: submit resolves to pending_review (browser API mock). */
export async function installVendorClipSubmitMock(page: Page): Promise<{ submits: number }> {
  const state = { submits: 0 };
  await page.route("**/clips/drafts**", async (route) => {
    if (route.request().method() === "POST") {
      await json(
        route,
        {
          id: "e2e00000-0000-4000-8000-0000000000d1",
          status: "draft",
          upload: { url: "https://example.invalid/upload", fields: {} },
        },
        201,
      );
      return;
    }
    return route.fallback();
  });
  await page.route("**/clips/*/submit**", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    state.submits += 1;
    await json(route, { id: CLIP_ID, status: "pending_review" });
  });
  return state;
}