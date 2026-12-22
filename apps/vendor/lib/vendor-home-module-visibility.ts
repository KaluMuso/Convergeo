import type { VendorNavCapabilities } from "./nav-capabilities";

/** Home dashboard capability rails (Batch Q2 / capabilities-model.md). */
export type VendorHomeModuleKey = "products" | "services" | "events" | "wholesale";

export type VendorHomeModuleVisibilityInput = {
  /** Pilot / platform gates from nav resolution (services_live, events_live). */
  nav: Pick<VendorNavCapabilities, "services" | "events">;
  /** From GET /kyc/status capabilities (fail closed when unknown). */
  kyc: {
    wholesale: boolean;
    organiseEvents: boolean;
  };
};

/**
 * Which home modules may render. Vendor-specific gates use existing KYC capabilities;
 * platform kill switches come from nav flags. Products is core — always on.
 */
export function visibleVendorHomeModules(
  input: VendorHomeModuleVisibilityInput,
): VendorHomeModuleKey[] {
  const modules: VendorHomeModuleKey[] = ["products"];
  if (input.nav.services) {
    modules.push("services");
  }
  if (input.nav.events && input.kyc.organiseEvents) {
    modules.push("events");
  }
  if (input.kyc.wholesale) {
    modules.push("wholesale");
  }
  return modules;
}

export function isVendorHomeModuleVisible(
  key: VendorHomeModuleKey,
  input: VendorHomeModuleVisibilityInput,
): boolean {
  return visibleVendorHomeModules(input).includes(key);
}
