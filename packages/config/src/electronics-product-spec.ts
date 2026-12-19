/** Commission key for the Electronics department (incl. Solar & Power subcategories). */
export const ELECTRONICS_COMMISSION_KEY = "electronics" as const;

/** Canonical `products.spec` JSON keys for electronics / solar listings. */
export const ELECTRONICS_SPEC_KEYS = [
  "warranty",
  "wattage",
  "capacity",
  "model",
  "installation_available",
] as const;

export type ElectronicsSpecKey = (typeof ELECTRONICS_SPEC_KEYS)[number];

const RESERVED = new Set<string>(ELECTRONICS_SPEC_KEYS);

export type ElectronicsSpecFormValues = {
  warranty: string;
  wattage: string;
  capacity: string;
  model: string;
  /** Empty when the vendor did not choose. */
  installationAvailable: "" | "yes" | "no";
};

export const EMPTY_ELECTRONICS_SPEC: ElectronicsSpecFormValues = {
  warranty: "",
  wattage: "",
  capacity: "",
  model: "",
  installationAvailable: "",
};

export function isElectronicsCategory(commissionKey: string | undefined | null): boolean {
  return commissionKey === ELECTRONICS_COMMISSION_KEY;
}

export function isReservedElectronicsSpecKey(key: string): boolean {
  return RESERVED.has(key.trim().toLowerCase());
}

function trimField(value: string, maxLen: number): string {
  return value.trim().slice(0, maxLen);
}

/** Build the standardized spec fragment from vendor form state (omits empty fields). */
export function electronicsSpecToRecord(values: ElectronicsSpecFormValues): Record<string, string> {
  const record: Record<string, string> = {};
  const warranty = trimField(values.warranty, 120);
  const wattage = trimField(values.wattage, 40);
  const capacity = trimField(values.capacity, 40);
  const model = trimField(values.model, 120);
  if (warranty) record.warranty = warranty;
  if (wattage) record.wattage = wattage;
  if (capacity) record.capacity = capacity;
  if (model) record.model = model;
  if (values.installationAvailable === "yes" || values.installationAvailable === "no") {
    record.installation_available = values.installationAvailable;
  }
  return record;
}

function installationFromSpec(raw: unknown): "" | "yes" | "no" {
  if (raw === true || raw === "true" || raw === "yes" || raw === "Yes") return "yes";
  if (raw === false || raw === "false" || raw === "no" || raw === "No") return "no";
  return "";
}

export function parseElectronicsSpecFromRecord(
  spec: Record<string, unknown> | null | undefined,
): ElectronicsSpecFormValues {
  if (!spec) return { ...EMPTY_ELECTRONICS_SPEC };
  const text = (key: ElectronicsSpecKey) => {
    const raw = spec[key];
    return typeof raw === "string" ? raw.trim() : raw != null ? String(raw).trim() : "";
  };
  return {
    warranty: text("warranty"),
    wattage: text("wattage"),
    capacity: text("capacity"),
    model: text("model"),
    installationAvailable: installationFromSpec(spec.installation_available),
  };
}

export function mergeElectronicsAndFreeformSpec(
  electronics: Record<string, string>,
  freeform: Record<string, string> | null,
): Record<string, string> | null {
  const merged: Record<string, string> = { ...electronics };
  if (freeform) {
    for (const [key, value] of Object.entries(freeform)) {
      if (!isReservedElectronicsSpecKey(key)) {
        merged[key] = value;
      }
    }
  }
  return Object.keys(merged).length > 0 ? merged : null;
}

/** Whether a category path is under the electronics department (for PLP facets). */
export function isElectronicsCategoryPath(categoryPath: string | undefined | null): boolean {
  if (!categoryPath) return false;
  const normalized = categoryPath
    .trim()
    .toLowerCase()
    .replace(/^\/+|\/+$/g, "");
  return normalized === ELECTRONICS_COMMISSION_KEY || normalized.startsWith("electronics/");
}
