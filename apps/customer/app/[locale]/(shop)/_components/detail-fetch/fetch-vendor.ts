import { createApiClient } from "@vergeo/config";

import { absoluteApiUrl, getApiBaseUrl } from "../../../../../lib/api-base-url";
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

export async function fetchVendorProfile(
  slug: string,
  options?: VendorProfileFetchOptions,
): Promise<VendorFetchResult> {
  const url = absoluteApiUrl(`/directory/${encodeURIComponent(slug)}`);
  if (!url) return { kind: "unavailable" };
  const revalidate = options?.revalidate ?? 3600;
  const cacheInit =
    revalidate === false
      ? ({ cache: "no-store" } as const)
      : ({ next: { revalidate, tags: [`vendor:${slug}`, "directory"] } } as const);
  try {
    const response = await fetch(url, {
      ...cacheInit,
      redirect: "manual",
    });
    if (response.status === 301 || response.status === 302 || response.status === 308) {
      const target = parseVendorRedirectSlug(response.headers.get("location") ?? "", slug);
      return target ? { kind: "redirect", slug: target } : { kind: "not_found" };
    }
    if (response.status === 404) return { kind: "not_found" };
    if (!response.ok) return { kind: "unavailable" };
    return { kind: "vendor", data: (await response.json()) as VendorProfilePayload };
  } catch {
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
