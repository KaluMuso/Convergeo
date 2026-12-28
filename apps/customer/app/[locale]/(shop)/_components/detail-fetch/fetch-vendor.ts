import { createApiClient } from "@vergeo/config";

import { absoluteApiUrl, getApiBaseUrl } from "../../../../../lib/api-base-url";
import { fetchRead, hasUsedRetry, isConnectionFailure } from "../../../../../lib/fetch-read";
export type VendorProfilePayload = Record<string, unknown>;
export type VendorFetchResult =
  | { kind: "vendor"; data: VendorProfilePayload }
  | { kind: "redirect"; slug: string }
  | { kind: "not_found" }
  | { kind: "unavailable" };

/** API answers 301 /directory/<current> when a shop changed its slug (one-time change). */
function parseVendorRedirectSlug(location: string, currentSlug: string): string | null {
  const pathOnly = (location.split("?")[0] ?? location).replace(/^https?:\/\/[^/]+/, "");
  const slug = decodeURIComponent(pathOnly.replace(/^\/directory\//, "").replace(/\/$/, ""));
  return slug && slug !== currentSlug && !slug.includes("/") ? slug : null;
}
type VendorProfileFetchOptions = {
  /** When set, overrides the default 3600s ISR revalidation (use `false` for no-store). */
  revalidate?: number | false;
};

/**
 * Thrown for a 429 from the API. A rate-limited render must not be turned into a page:
 * rendering the "unavailable" panel would let ISR keep it for the full revalidate window,
 * replacing a good cached shop page. Throwing keeps the last good page (or, with no cache
 * yet, shows the error boundary, which is not cached).
 */
export class VendorRateLimitedError extends Error {
  constructor() {
    super("Directory API rate limited this request");
    this.name = "VendorRateLimitedError";
  }
}

export async function fetchVendorProfile(
  slug: string,
  options?: VendorProfileFetchOptions,
): Promise<VendorFetchResult> {
  const url = absoluteApiUrl(`/directory/${encodeURIComponent(slug)}`);
  if (!url) return { kind: "unavailable" };
  const revalidate = options?.revalidate ?? 3600;
  const cacheInit: RequestInit =
    revalidate === false
      ? { cache: "no-store" }
      : { next: { revalidate, tags: [`vendor:${slug}`, "directory"] } };
  let rateLimited = false;
  let response: Response | undefined;
  try {
    response = await fetchRead(url, {
      ...cacheInit,
      redirect: "manual",
    });
    if (response.status === 429) {
      rateLimited = true;
      throw new VendorRateLimitedError();
    }
    if (response.status === 301 || response.status === 302 || response.status === 308) {
      const target = parseVendorRedirectSlug(response.headers.get("location") ?? "", slug);
      return target ? { kind: "redirect", slug: target } : { kind: "not_found" };
    }
    if (response.status === 404) return { kind: "not_found" };
    if (!response.ok) return { kind: "unavailable" };
    return { kind: "vendor", data: (await response.json()) as VendorProfilePayload };
  } catch (firstError) {
    if (rateLimited) throw new VendorRateLimitedError();
    // fetchRead already tried twice on a connection failure: stop there (King: one retry).
    if (isConnectionFailure(firstError) || hasUsedRetry(firstError) || hasUsedRetry(response))
      return { kind: "unavailable" };
    try {
      const client = createApiClient({ baseUrl: getApiBaseUrl() });
      return {
        kind: "vendor",
        data: await client.request(`/directory/${encodeURIComponent(slug)}`),
      };
    } catch (error) {
      const status =
        typeof error === "object" && error && "status" in error
          ? (error as { status: number }).status
          : null;
      return status === 404 ? { kind: "not_found" } : { kind: "unavailable" };
    }
  }
}
