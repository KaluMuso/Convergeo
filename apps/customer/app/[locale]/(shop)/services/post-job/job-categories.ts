import { absoluteApiUrl } from "../../../../../lib/api-base-url";
import { fetchRead } from "../../../../../lib/fetch-read";

export type JobCategory = { slug: string; parent_slug: string | null; name: string };

/** The original eight, used when the published list can't be read. */
export const FALLBACK_JOB_CATEGORIES: readonly JobCategory[] = [
  "beauty",
  "food-catering",
  "auto",
  "printing-creative",
  "home-services",
  "tech-services",
  "cleaning",
  "tailoring",
].map((slug) => ({ slug, parent_slug: null, name: slug }));

/** The published slug for a category from a link or a saved draft (old underscore names too). */
export function matchCategory(
  value: string | undefined,
  categories: readonly JobCategory[],
): string | undefined {
  const slug = value?.replace(/_/g, "-");
  return categories.find((item) => item.slug === slug)?.slug;
}

function isJobCategory(value: unknown): value is JobCategory {
  if (typeof value !== "object" || value === null) return false;
  const row = value as Record<string, unknown>;
  return typeof row.slug === "string" && typeof row.name === "string";
}

/**
 * Categories a customer can post a job in. Every top level is kept, and a sub-category whose
 * parent is not published moves to the top level, so none is unreachable.
 */
export async function fetchJobCategories(): Promise<readonly JobCategory[]> {
  const url = absoluteApiUrl("/categories/services");
  if (!url) return FALLBACK_JOB_CATEGORIES;
  try {
    const response = await fetchRead(url, {
      next: { revalidate: 300 },
      signal: AbortSignal.timeout(2_000),
    });
    if (!response.ok) return FALLBACK_JOB_CATEGORIES;
    const published: unknown = await response.json();
    const rows = Array.isArray(published) ? published.filter(isJobCategory) : [];
    const tops = new Set(rows.filter((row) => !row.parent_slug).map((row) => row.slug));
    return rows.length > 0
      ? rows.map(({ slug, name, parent_slug }) => ({
          slug,
          name,
          parent_slug: parent_slug && tops.has(parent_slug) ? parent_slug : null,
        }))
      : FALLBACK_JOB_CATEGORIES;
  } catch {
    return FALLBACK_JOB_CATEGORIES;
  }
}
