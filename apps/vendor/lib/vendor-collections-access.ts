import { fetchPilotHideConfig } from "./pilot-hide-config";

/** Fail closed when `vendor_collections` is OFF in pilot-hide config. */
export async function isVendorCollectionsAccessible(): Promise<boolean> {
  const config = await fetchPilotHideConfig();
  return config.vendorCollections;
}
