import { absoluteApiUrl } from "../../../../../lib/api-base-url";
import { fetchRead } from "../../../../../lib/fetch-read";

export type PickupLocation = {
  id: string;
  landmark: string;
  lat: number;
  lng: number;
};

export type PickupLocationsResult = {
  branchTracked: boolean;
  locations: PickupLocation[];
};

/**
 * Active branches carrying a branch-tracked listing (GET
 * /products/listings/{id}/pickup-locations) — the PDP's required-branch
 * selection reads this before Add to Cart can be enabled. Fails closed on
 * any error: an unreachable/erroring API never silently treats a listing as
 * "no branch needed" (`branchTracked: false` here is what gates whether the
 * picker even renders, so a false negative would let a real branch-tracked
 * add-to-cart through with no pickup_location_id).
 */
/**
 * The signed-in buyer's access token, if any. The API resolves wholesale
 * eligibility from the Bearer header (not cookies), so a verified business buyer
 * needs it to see a wholesale listing here. Anonymous/failed lookups send none.
 */
async function currentAccessToken(): Promise<string | null> {
  try {
    const { createBrowserClient } = await import("@vergeo/auth/browser-client");
    const { data } = await createBrowserClient().auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}

export async function fetchPickupLocations(listingId: string): Promise<PickupLocationsResult> {
  const url = absoluteApiUrl(
    `/products/listings/${encodeURIComponent(listingId)}/pickup-locations`,
  );
  if (!url) {
    throw new Error("pickup-locations API unavailable");
  }
  const token = await currentAccessToken();
  const response = await fetchRead(url, {
    credentials: "include",
    ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
  });
  if (!response.ok) {
    throw new Error(`pickup-locations request failed (${response.status})`);
  }
  const payload = (await response.json()) as {
    branch_tracked: boolean;
    locations: Array<{
      id: string;
      landmark: string;
      lat: number;
      lng: number;
    }>;
  };
  return {
    branchTracked: payload.branch_tracked,
    locations: payload.locations.map((location) => ({
      id: location.id,
      landmark: location.landmark,
      lat: location.lat,
      lng: location.lng,
    })),
  };
}
