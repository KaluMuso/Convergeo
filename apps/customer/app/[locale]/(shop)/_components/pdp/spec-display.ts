import type { ElectronicsSpecKey } from "@vergeo/config";

export type SpecDisplayLabels = {
  keys: Record<ElectronicsSpecKey, string>;
  installationYes: string;
  installationNo: string;
};

const STANDARD_KEYS = new Set<string>([
  "warranty",
  "wattage",
  "capacity",
  "model",
  "installation_available",
]);

export function resolveSpecRowLabel(key: string, labels: SpecDisplayLabels): string {
  if (STANDARD_KEYS.has(key) && key in labels.keys) {
    return labels.keys[key as ElectronicsSpecKey];
  }
  return key.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase());
}

export function formatSpecRowValue(key: string, value: string, labels: SpecDisplayLabels): string {
  if (key === "installation_available") {
    const normalized = value.trim().toLowerCase();
    if (normalized === "yes" || normalized === "true") return labels.installationYes;
    if (normalized === "no" || normalized === "false") return labels.installationNo;
  }
  return value;
}
