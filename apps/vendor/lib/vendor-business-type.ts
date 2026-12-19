/**
 * Vendor "business type" for type-specific UX (flag `vendor_type_views`).
 *
 * Canonical values: shop | wholesaler | service_provider | event_organiser |
 * transporter | institution.
 *
 * Server persistence today goes through `vendors.business_archetype` (mapped).
 * A dedicated `vendor_business_type` column is tracked in
 * docs/ops/coordinator-notes/vendor-type-views.md.
 */

export const VENDOR_BUSINESS_TYPES = [
  "shop",
  "wholesaler",
  "service_provider",
  "event_organiser",
  "transporter",
  "institution",
] as const;

export type VendorBusinessType = (typeof VENDOR_BUSINESS_TYPES)[number];

const TYPE_SET = new Set<string>(VENDOR_BUSINESS_TYPES);

export function isVendorBusinessType(
  value: string | null | undefined,
): value is VendorBusinessType {
  return typeof value === "string" && TYPE_SET.has(value);
}

/** Maps UX type → persisted `vendors.business_archetype` (existing CHECK values). */
export function mapVendorTypeToBusinessArchetype(type: VendorBusinessType): string {
  switch (type) {
    case "shop":
      return "registered_retailer";
    case "wholesaler":
      return "importer_wholesaler";
    case "service_provider":
      return "service_professional";
    case "event_organiser":
      return "event_organiser";
    case "transporter":
      return "market_trader";
    case "institution":
      return "registered_retailer";
    default: {
      const _exhaustive: never = type;
      return _exhaustive;
    }
  }
}

const ARCHETYPE_TO_TYPE: Record<string, VendorBusinessType> = {
  registered_retailer: "shop",
  importer_wholesaler: "wholesaler",
  service_professional: "service_provider",
  event_organiser: "event_organiser",
  market_trader: "transporter",
  manufacturer: "shop",
};

export function inferVendorBusinessTypeFromArchetype(
  businessArchetype: string | null | undefined,
): VendorBusinessType | null {
  if (!businessArchetype) {
    return null;
  }
  return ARCHETYPE_TO_TYPE[businessArchetype] ?? null;
}

export function resolveVendorBusinessType(input: {
  preferred: string | null | undefined;
  businessArchetype: string | null | undefined;
}): VendorBusinessType | null {
  if (isVendorBusinessType(input.preferred)) {
    return input.preferred;
  }
  return inferVendorBusinessTypeFromArchetype(input.businessArchetype);
}

const LOCAL_KEY_PREFIX = "vergeo5-vendor-business-type";

function localKey(userId: string): string {
  return `${LOCAL_KEY_PREFIX}:${userId}`;
}

export function readVendorBusinessTypeLocal(userId: string): VendorBusinessType | null {
  if (typeof window === "undefined" || !userId) {
    return null;
  }
  try {
    const raw = window.localStorage.getItem(localKey(userId));
    return isVendorBusinessType(raw) ? raw : null;
  } catch {
    return null;
  }
}

export function writeVendorBusinessTypeLocal(userId: string, type: VendorBusinessType): void {
  if (typeof window === "undefined" || !userId) {
    return;
  }
  try {
    window.localStorage.setItem(localKey(userId), type);
  } catch {
    // Quota / private mode — UX still works via business_archetype mapping.
  }
}

export function clearVendorBusinessTypeLocal(userId: string): void {
  if (typeof window === "undefined" || !userId) {
    return;
  }
  try {
    window.localStorage.removeItem(localKey(userId));
  } catch {
    // ignore
  }
}
