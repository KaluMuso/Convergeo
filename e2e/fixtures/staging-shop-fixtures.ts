import { SEED } from "./seed";

import type { Page, Route } from "@playwright/test";

/**
 * Browser-side API doubles aligned with `seed.generated.ts` (staging synthetic
 * contract). Used when `paymentMockMode()` keeps checkout honest without a live
 * pay leg but the browse surfaces still need a buyable PDP/cart.
 */

const LISTING_ID = "e2e00000-0000-4000-8000-0000000000l1";
const PRODUCT_ID = "e2e00000-0000-4000-8000-0000000000p1";

function json(route: Route, body: unknown, status = 200): Promise<void> {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

export type StagingShopMockOptions = {
  /** When true, the canonical product title does not match SEED (negative probe). */
  brokenFixture?: boolean;
  subtotalNgwee?: number;
};

export function canonicalProductTitle(broken: boolean): string {
  return broken ? "DELIBERATELY WRONG FIXTURE TITLE" : SEED.product.name;
}

/** Minimal product payload for `GET /products/{slug}` and listing reads. */
export function stagingProductFixture(options: StagingShopMockOptions = {}) {
  const unit = options.subtotalNgwee ?? 25_000;
  const title = canonicalProductTitle(Boolean(options.brokenFixture));
  return {
    id: PRODUCT_ID,
    slug: SEED.product.slug,
    name: title,
    description: "E2E staging-style synthetic product",
    listings: [
      {
        id: LISTING_ID,
        title,
        price_ngwee: unit,
        condition: "new",
        in_stock: true,
        vendor: {
          id: "e2e00000-0000-4000-8000-0000000000v1",
          slug: SEED.vendor.slug,
          display_name: SEED.vendor.displayName,
          preferred_badge: false,
          rating_avg: 4.5,
          rating_count: 12,
          location: { landmark: SEED.address.landmark, lat: -15.4, lng: 28.3 },
          verified: true,
        },
        pickup_branches: [],
        sale_unit: "each",
        max_qty: 10,
      },
    ],
  };
}

export async function installStagingShopMocks(
  page: Page,
  options: StagingShopMockOptions = {},
): Promise<void> {
  const unit = options.subtotalNgwee ?? 25_000;
  const product = stagingProductFixture(options);

  await page.route(`**/products/${SEED.product.slug}**`, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await json(route, product);
  });

  await page.route("**/catalog/listings**", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    await json(route, {
      items: [
        {
          id: LISTING_ID,
          product_slug: SEED.product.slug,
          title: product.name,
          price_ngwee: unit,
          vendor_slug: SEED.vendor.slug,
          vendor_name: SEED.vendor.displayName,
        },
      ],
      next_cursor: null,
    });
  });

  await page.route("**/cart**", async (route) => {
    const method = route.request().method();
    if (method === "GET") {
      await json(route, {
        cart_id: "e2e-staging-cart",
        items: [
          {
            id: "e2e00000-0000-4000-8000-0000000000i1",
            listing_id: LISTING_ID,
            qty: 1,
            unit_price_ngwee: unit,
            line_total_ngwee: unit,
            title_override: product.name,
          },
        ],
        vendor_groups: [],
        subtotal_ngwee: unit,
        conflicts: [],
      });
      return;
    }
    if (method === "POST" && route.request().url().includes("/cart/items")) {
      await json(route, { ok: true }, 201);
      return;
    }
    return route.fallback();
  });
}