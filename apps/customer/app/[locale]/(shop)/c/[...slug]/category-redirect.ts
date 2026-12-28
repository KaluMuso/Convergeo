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
  if (!row) {
    return null;
  }
  // A saved path can carry stray slashes ("/leaf"). Trim them, so a one-segment path is never
  // treated as a parent path and a category can never redirect to its own address.
  const path = row.path.replace(/^\/+|\/+$/g, "");
  if (path === leaf || !path.endsWith(`/${leaf}`)) {
    return null;
  }
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(search)) {
    for (const item of Array.isArray(value) ? value : value === undefined ? [] : [value]) {
      query.append(key, item);
    }
  }
  const suffix = query.size > 0 ? `?${query.toString()}` : "";
  return `/${locale}/c/${path}${suffix}`;
}

/**
 * True when the category list loaded fine and one segment of the address is not a category
 * (a typo or an old link). The page then answers "not found" instead of a 200 "Nothing here yet",
 * which tells a buyer the address is wrong and keeps search engines from indexing it.
 * "all" is the catch-all browse page. An empty list means the lookup is not trustworthy.
 */
export function isUnknownCategoryPath(
  slug: readonly string[],
  rows: readonly { slug: string }[],
): boolean {
  if (rows.length === 0 || (slug.length === 1 && slug[0] === "all")) {
    return false;
  }
  const known = new Set(rows.map((row) => row.slug));
  return slug.some((part) => !known.has(part));
}
