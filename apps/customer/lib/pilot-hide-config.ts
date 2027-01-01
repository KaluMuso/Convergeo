import { cache } from "react";

import { absoluteApiUrl } from "./api-base-url";
import { fetchRead } from "./fetch-read";

/** Booleans from ``GET /public/config/pilot-hide`` — wishlist requires explicit opt-in. */
export type PilotHideConfig = {
  wishlist: boolean;
  vendorImports: boolean;
  businessBuyers: boolean;
  vendorCollections: boolean;
  vendorBulkPrice: boolean;
  adsFlashDeals: boolean;
  askVergeo: boolean;
};

export const DEFAULT_PILOT_HIDE_CONFIG: PilotHideConfig = {
  wishlist: false,
  vendorImports: true,
  businessBuyers: true,
  vendorCollections: true,
  vendorBulkPrice: true,
  adsFlashDeals: true,
  askVergeo: true,
};

/**
 * Used when the config endpoint is configured but unreachable or errors. Everything stays
 * fail-open except wishlist and Ask: its tab/FAB would otherwise show (layout render) while /ask itself
 * 404s (a later render that did get the real ``ask_vergeo: false``). Hiding Ask on a failed
 * read can never produce a dead link.
 */
export const FAILED_FETCH_PILOT_HIDE_CONFIG: PilotHideConfig = {
  ...DEFAULT_PILOT_HIDE_CONFIG,
  askVergeo: false,
};

export function parsePilotHideConfig(payload: unknown): PilotHideConfig {
  if (typeof payload !== "object" || payload === null) {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
  const record = payload as Record<string, unknown>;
  return {
    wishlist: record.wishlist === true,
    vendorImports: record.vendor_imports !== false,
    businessBuyers: record.business_buyers !== false,
    vendorCollections: record.vendor_collections !== false,
    vendorBulkPrice: record.vendor_bulk_price !== false,
    adsFlashDeals: record.ads_flash_deals !== false,
    askVergeo: record.ask_vergeo !== false,
  };
}

export const fetchPilotHideConfig = cache(async (): Promise<PilotHideConfig> => {
  const url = absoluteApiUrl("/public/config/pilot-hide");
  if (!url) {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
  // The isolated CI perf harness only proxies an allowlist of API paths; do not
  // block page renders on an upstream it does not serve.
  if (process.env.CI_PERF_HARNESS === "1") {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
  try {
    const response = await fetchRead(url, {
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(1_500),
    });
    if (!response.ok) {
      return FAILED_FETCH_PILOT_HIDE_CONFIG;
    }
    return parsePilotHideConfig(await response.json());
  } catch {
    return FAILED_FETCH_PILOT_HIDE_CONFIG;
  }
});
