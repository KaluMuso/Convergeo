import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchCategorySitemapSlugs } from "./sitemap-sources";

type Row = Record<string, unknown>;

const tables: Record<string, Row[]> = {
  categories: [
    { path: "electronics", prohibited: false },
    { path: "electronics/cameras", prohibited: false },
    { path: "event-tickets", prohibited: false },
  ],
  search_documents: [
    {
      category_path: "electronics/cameras",
      updated_at: "2026-12-01T00:00:00Z",
      price_min_ngwee: 5000,
    },
    // Catalogue product with no live listing.
    { category_path: "event-tickets", updated_at: "2026-12-01T00:00:00Z", price_min_ngwee: null },
  ],
};

// Applies the `.not(column, "is", null)` filters; other filters are not under test.
function query(rows: Row[]) {
  const builder = {
    select: () => builder,
    eq: () => builder,
    not: (column: string) => query(rows.filter((row) => !(column in row) || row[column] !== null)),
    then: (resolve: (value: { data: Row[]; error: null }) => unknown) =>
      resolve({ data: rows, error: null }),
  };
  return builder;
}

vi.mock("@vergeo/auth/browser-client", () => ({
  createBrowserClient: () => ({ from: (name: string) => query(tables[name] ?? []) }),
}));

describe("fetchCategorySitemapSlugs", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("lists only categories that have a product with a live listing", async () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "https://example.supabase.co");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "anon");

    await expect(fetchCategorySitemapSlugs()).resolves.toEqual([
      "all",
      "electronics",
      "electronics/cameras",
    ]);
  });
});
