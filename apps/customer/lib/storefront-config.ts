import { absoluteApiUrl, getApiBaseUrl } from "./api-base-url";
import { fetchRead } from "./fetch-read";

/**
 * Read-only storefront display thresholds from `GET /public/config/storefront`
 * (platform_config on the API). Any field is `null` when the API is unreachable or
 * returns an invalid value — callers must hide the dependent UI rather than invent a
 * number, so the storefront never advertises a threshold the API does not enforce.
 */
export type StorefrontConfig = {
  freeDeliveryThresholdNgwee: number | null;
  lowStockThreshold: number | null;
  /** Growth feature flags (default OFF; the API enforces them again). */
  coupons: boolean;
  giftOrders: boolean;
  birthdays: boolean;
  /** Pilot gate: false = services / events show "coming soon" and are not bookable. */
  servicesLive: boolean;
  /** Ways to get a service besides posting a job, each with its own switch. */
  servicesBookNow: boolean;
  servicesFreeRequests: boolean;
  servicesDirectQuotes: boolean;
  eventsLive: boolean;
  /** Per-checkout pilot cap (ngwee); null when unset or off. */
  pilotMaxOrderNgwee: number | null;
  /** Public product Q&A (`product_questions` flag on the API). */
  productQuestionsEnabled: boolean;
};

export const EMPTY_STOREFRONT_CONFIG: StorefrontConfig = {
  freeDeliveryThresholdNgwee: null,
  lowStockThreshold: null,
  coupons: false,
  giftOrders: false,
  birthdays: false,
  servicesLive: false,
  servicesBookNow: false,
  servicesFreeRequests: false,
  servicesDirectQuotes: false,
  eventsLive: false,
  pilotMaxOrderNgwee: null,
  productQuestionsEnabled: false,
};

function nonNegativeInt(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

export function parseStorefrontConfig(payload: unknown): StorefrontConfig {
  if (typeof payload !== "object" || payload === null) {
    return EMPTY_STOREFRONT_CONFIG;
  }
  const record = payload as Record<string, unknown>;
  const threshold = nonNegativeInt(record.free_delivery_threshold_ngwee);
  return {
    // 0 would divide by zero in the progress bar and means "no threshold".
    freeDeliveryThresholdNgwee: threshold !== null && threshold > 0 ? threshold : null,
    lowStockThreshold: nonNegativeInt(record.low_stock_threshold),
    coupons: record.coupons_enabled === true,
    giftOrders: record.gift_orders_enabled === true,
    birthdays: record.birthday_greetings_enabled === true,
    servicesLive: record.services_live === true,
    servicesBookNow: record.services_book_now === true,
    servicesFreeRequests: record.services_free_requests === true,
    servicesDirectQuotes: record.services_direct_quotes === true,
    eventsLive: record.events_live === true,
    pilotMaxOrderNgwee: (() => {
      const cap = nonNegativeInt(record.pilot_max_order_ngwee);
      return cap !== null && cap > 0 ? cap : null;
    })(),
    productQuestionsEnabled: record.product_questions_enabled === true,
  };
}

/** Server-side fetch (ISR-friendly). Never throws. */
export async function fetchStorefrontConfig(): Promise<StorefrontConfig> {
  const url = absoluteApiUrl("/public/config/storefront");
  if (!url) {
    return EMPTY_STOREFRONT_CONFIG;
  }
  try {
    const response = await fetchRead(url, {
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(2_000),
    });
    if (!response.ok) {
      return EMPTY_STOREFRONT_CONFIG;
    }
    return parseStorefrontConfig(await response.json());
  } catch {
    return EMPTY_STOREFRONT_CONFIG;
  }
}

let clientCache: Promise<StorefrontConfig> | null = null;

/** Browser-side fetch, memoised per page load. Never throws. */
export function fetchStorefrontConfigClient(): Promise<StorefrontConfig> {
  if (clientCache) {
    return clientCache;
  }
  const base = getApiBaseUrl();
  if (!base) {
    return Promise.resolve(EMPTY_STOREFRONT_CONFIG);
  }
  const pending = fetch(`${base.replace(/\/$/, "")}/public/config/storefront`)
    .then(async (response) =>
      response.ok ? parseStorefrontConfig(await response.json()) : EMPTY_STOREFRONT_CONFIG,
    )
    .catch(() => EMPTY_STOREFRONT_CONFIG)
    .then((config) => {
      if (config === EMPTY_STOREFRONT_CONFIG) {
        clientCache = null; // retry on next mount after a failure
      }
      return config;
    });
  clientCache = pending;
  return pending;
}

export function resetStorefrontConfigCacheForTests(): void {
  clientCache = null;
}
