/** Expected shipping weight per unit (grams) for selected leaf categories. */
export type CategoryWeightRange = {
  slug: string;
  minGrams: number;
  maxGrams: number;
};

/** Small pilot table: warn only when category slug matches and weight is outside the band. */
export const CATEGORY_WEIGHT_GRAMS_RANGES: readonly CategoryWeightRange[] = [
  {
    slug: "paper-notebooks",
    minGrams: 250,
    maxGrams: 8_000,
  },
  {
    slug: "pens-writing",
    minGrams: 3,
    maxGrams: 500,
  },
  {
    slug: "mobile-phones",
    minGrams: 80,
    maxGrams: 500,
  },
  {
    slug: "rice-grains",
    minGrams: 200,
    maxGrams: 50_000,
  },
  {
    slug: "office-furniture",
    minGrams: 2_000,
    maxGrams: 80_000,
  },
  {
    slug: "mattresses",
    minGrams: 5_000,
    maxGrams: 120_000,
  },
] as const;

const bySlug = new Map(CATEGORY_WEIGHT_GRAMS_RANGES.map((row) => [row.slug, row] as const));

export function categoryWeightRange(
  categorySlug: string | null | undefined,
): CategoryWeightRange | undefined {
  if (!categorySlug?.trim()) return undefined;
  return bySlug.get(categorySlug.trim());
}
