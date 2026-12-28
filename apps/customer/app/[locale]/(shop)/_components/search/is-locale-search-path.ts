/** In-page search on `/{locale}/search` — hide header affordance to avoid duplicates. */
export function isLocaleSearchPath(pathname: string | null): boolean {
  if (!pathname) return false;
  const segments = pathname.split("/").filter(Boolean);
  return segments.at(-1) === "search";
}
