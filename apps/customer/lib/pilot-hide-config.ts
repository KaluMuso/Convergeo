import { absoluteApiUrl, getApiBaseUrl } from "./api-base-url";

/** Booleans from ``GET /public/config/pilot-hide`` — fail-open (all true) when unreachable. */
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
  wishlist: true,
  vendorImports: true,
  businessBuyers: true,
  vendorCollections: true,
  vendorBulkPrice: true,
  adsFlashDeals: true,
  askVergeo: true,
};

export function parsePilotHideConfig(payload: unknown): PilotHideConfig {
  if (typeof payload !== "object" || payload === null) {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
  const record = payload as Record<string, unknown>;
  return {
    wishlist: record.wishlist !== false,
    vendorImports: record.vendor_imports !== false,
    businessBuyers: record.business_buyers !== false,
    vendorCollections: record.vendor_collections !== false,
    vendorBulkPrice: record.vendor_bulk_price !== false,
    adsFlashDeals: record.ads_flash_deals !== false,
    askVergeo: record.ask_vergeo !== false,
  };
}

export async function fetchPilotHideConfig(): Promise<PilotHideConfig> {
  const url = absoluteApiUrl("/public/config/pilot-hide");
  if (!url) {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
  try {
    const response = await fetch(url, {
      next: { revalidate: 60 },
      signal: AbortSignal.timeout(5_000),
    });
    if (!response.ok) {
      return DEFAULT_PILOT_HIDE_CONFIG;
    }
    return parsePilotHideConfig(await response.json());
  } catch {
    return DEFAULT_PILOT_HIDE_CONFIG;
  }
}

let clientCache: Promise<PilotHideConfig> | null = null;

export function fetchPilotHideConfigClient(): Promise<PilotHideConfig> {
  if (clientCache) {
    return clientCache;
  }
  const base = getApiBaseUrl();
  if (!base) {
    return Promise.resolve(DEFAULT_PILOT_HIDE_CONFIG);
  }
  const timeoutSignal =
    typeof AbortSignal.timeout === "function" ? AbortSignal.timeout(5_000) : undefined;
  const pending = fetch(`${base.replace(/\/$/, "")}/public/config/pilot-hide`, {
    ...(timeoutSignal ? { signal: timeoutSignal } : {}),
  })
    .then(async (response) =>
      response.ok ? parsePilotHideConfig(await response.json()) : DEFAULT_PILOT_HIDE_CONFIG,
    )
    .catch(() => DEFAULT_PILOT_HIDE_CONFIG)
    .then((config) => {
      if (config === DEFAULT_PILOT_HIDE_CONFIG) {
        clientCache = null;
      }
      return config;
    });
  clientCache = pending;
  return pending;
}

export function resetPilotHideConfigCacheForTests(): void {
  clientCache = null;
}
