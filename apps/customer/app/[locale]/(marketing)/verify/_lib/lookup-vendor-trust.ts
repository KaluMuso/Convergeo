import {
  fetchVendorProfile,
  VendorRateLimitedError,
} from "../../../(shop)/_components/detail-fetch/fetch-vendor";

import {
  pickPublicVendorTrust,
  type PublicVendorTrust,
} from "./public-vendor-trust";

export type VendorTrustLookupResult =
  | { kind: "ok"; vendor: PublicVendorTrust; canonicalSlug: string }
  | { kind: "not_found" }
  | { kind: "unavailable" };

export async function lookupVendorTrust(
  slug: string,
): Promise<VendorTrustLookupResult> {
  let fetched: Awaited<ReturnType<typeof fetchVendorProfile>>;
  try {
    fetched = await fetchVendorProfile(slug, { revalidate: false });
  } catch (error) {
    // A rate-limited lookup shows the existing "unavailable" message, not the error page.
    if (error instanceof VendorRateLimitedError) return { kind: "unavailable" };
    throw error;
  }
  if (fetched.kind === "redirect") {
    return lookupVendorTrust(fetched.slug);
  }
  if (fetched.kind === "not_found") {
    return { kind: "not_found" };
  }
  if (fetched.kind === "unavailable") {
    return { kind: "unavailable" };
  }
  const vendor = pickPublicVendorTrust(fetched.data);
  if (!vendor) {
    return { kind: "unavailable" };
  }
  return { kind: "ok", vendor, canonicalSlug: vendor.slug };
}
