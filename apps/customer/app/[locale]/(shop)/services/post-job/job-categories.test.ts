import { afterEach, describe, expect, it, vi } from "vitest";

const fetchRead = vi.fn();
vi.mock("../../../../../lib/api-base-url", () => ({
  absoluteApiUrl: (path: string) => `https://api.test${path}`,
}));
vi.mock("../../../../../lib/fetch-read", () => ({
  fetchRead: (...args: unknown[]) => fetchRead(...args),
}));

import { FALLBACK_JOB_CATEGORIES, fetchJobCategories, matchCategory } from "./job-categories";

afterEach(() => fetchRead.mockReset());

describe("job categories", () => {
  it("offers what is published and keeps a sub-category reachable without its parent", async () => {
    fetchRead.mockResolvedValue(
      Response.json([
        { slug: "home-services", parent_slug: null, name: "Home services", sort: 1 },
        { slug: "plumbing", parent_slug: "home-services", name: "Plumbing", sort: 2 },
        { slug: "removals", parent_slug: "logistics-delivery", name: "Removals", sort: 3 },
        { slug: 7 },
      ]),
    );
    expect(await fetchJobCategories()).toEqual([
      { slug: "home-services", parent_slug: null, name: "Home services" },
      { slug: "plumbing", parent_slug: "home-services", name: "Plumbing" },
      { slug: "removals", parent_slug: null, name: "Removals" },
    ]);
  });

  it("falls back to the original eight when the list can't be read", async () => {
    fetchRead.mockRejectedValueOnce(new Error("network"));
    expect(await fetchJobCategories()).toBe(FALLBACK_JOB_CATEGORIES);
    fetchRead.mockResolvedValueOnce(Response.json([]));
    expect(await fetchJobCategories()).toBe(FALLBACK_JOB_CATEGORIES);
  });

  it("matches old underscore names and refuses unknown ones", () => {
    expect(matchCategory("home_services", FALLBACK_JOB_CATEGORIES)).toBe("home-services");
    expect(matchCategory("logistics", FALLBACK_JOB_CATEGORIES)).toBeUndefined();
  });
});
