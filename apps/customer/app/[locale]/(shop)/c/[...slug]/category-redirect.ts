type CategoryPathRow = { slug: string; path: string };

/**
 * A subcategory opened on its own slug (/c/paper-notebooks) lists nothing, while its full path
 * (/c/office-stationery/paper-notebooks) lists its products. Older shared links and the category
 * page used the bare slug, so send them to the full path. Returns null when no redirect applies.
 */
export function childCategoryRedirectPath(
  locale: string,
  slug: readonly string[],
  rows: readonly CategoryPathRow[],
  search: Record<string, string | string[] | undefined> = {},
): string | null {
  if (slug.length !== 1) {
    return null;
  }
  const leaf = slug[0];
  if (!leaf || leaf === "all") {
    return null;
  }
  const row = rows.find((candidate) => candidate.slug === leaf);
  if (!row || row.path === leaf || !row.path.endsWith(`/${leaf}`)) {
    return null;
  }
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(search)) {
    for (const item of Array.isArray(value) ? value : value === undefined ? [] : [value]) {
      query.append(key, item);
    }
  }
  const suffix = query.size > 0 ? `?${query.toString()}` : "";
  return `/${locale}/c/${row.path}${suffix}`;
}
