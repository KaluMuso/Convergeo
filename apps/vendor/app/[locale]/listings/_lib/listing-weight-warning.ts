import { categoryWeightRange } from "./category-weight-ranges";

export type ListingWeightWarningKind = "too_light" | "too_heavy";

/** Parse a vendor-entered grams field; invalid or empty input yields no warning. */
export function parseListingWeightGramsInput(input: string): number | null {
  const trimmed = input.trim();
  if (trimmed === "") return null;
  if (!/^\d+$/.test(trimmed)) return null;
  const grams = Number(trimmed);
  if (!Number.isSafeInteger(grams) || grams < 1 || grams > 10_000_000) return null;
  return grams;
}

export function listingWeightWarningKind(
  categorySlug: string | null | undefined,
  weightGramsInput: string,
): ListingWeightWarningKind | null {
  const grams = parseListingWeightGramsInput(weightGramsInput);
  if (grams === null) return null;
  const range = categoryWeightRange(categorySlug);
  if (!range) return null;
  if (grams < range.minGrams) return "too_light";
  if (grams > range.maxGrams) return "too_heavy";
  return null;
}

/** User-facing grams suffix, e.g. `2,500 g`. */
export function formatWeightGramsLabel(grams: number): string {
  return `${grams.toLocaleString("en-US")} g`;
}
