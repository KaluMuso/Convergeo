/** Expected shipping weight per unit (grams) for selected leaf categories. */
export type CategoryWeightRange = {
  /** Stable seed category id (see supabase/seed.sql). */
  categoryId: string;
  /** For PR review / ops — not shown in UI. */
  slug: string;
  minGrams: number;
  maxGrams: number;
};

/** Small pilot table: warn only when category id matches and weight is outside the band. */
export const CATEGORY_WEIGHT_GRAMS_RANGES: readonly CategoryWeightRange[] = [
  {
    categoryId: "d00000045-0000-4000-8000-000000000001",
    slug: "paper-notebooks",
    minGrams: 250,
    maxGrams: 8_000,
  },
  {
    categoryId: "d00000046-0000-4000-8000-000000000001",
    slug: "pens-writing",
    minGrams: 3,
    maxGrams: 500,
  },
  {
    categoryId: "d00000027-0000-4000-8000-000000000001",
    slug: "mobile-phones",
    minGrams: 80,
    maxGrams: 500,
  },
  {
    categoryId: "d00000001-0000-4000-8000-000000000001",
    slug: "rice-grains",
    minGrams: 200,
    maxGrams: 50_000,
  },
  {
    categoryId: "d00000047-0000-4000-8000-000000000001",
    slug: "office-furniture",
    minGrams: 2_000,
    maxGrams: 80_000,
  },
  {
    categoryId: "d00000044-0000-4000-8000-000000000001",
    slug: "mattresses",
    minGrams: 5_000,
    maxGrams: 120_000,
  },
] as const;

const byCategoryId = new Map(
  CATEGORY_WEIGHT_GRAMS_RANGES.map((row) => [row.categoryId, row] as const),
);

export function categoryWeightRange(
  categoryId: string | null | undefined,
): CategoryWeightRange | undefined {
  if (!categoryId?.trim()) return undefined;
  return byCategoryId.get(categoryId.trim());
}
