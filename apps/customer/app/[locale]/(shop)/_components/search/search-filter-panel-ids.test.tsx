// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/en/search",
  useSearchParams: () => new URLSearchParams(),
}));

import { SearchFilterPanel } from "./search-filter-panel";

const labels = {
  heading: "Filter products",
  price: "Price",
  minPrice: "Min",
  maxPrice: "Max",
  category: "Category",
  categoryAll: "All categories",
  apply: "Apply filters",
  clear: "Clear filters",
  facetCount: "{label} ({count})",
  priceRangeInvalid: "Min must be less than or equal to max",
};

afterEach(cleanup);

describe("SearchFilterPanel field ids", () => {
  it("renders the same field ids on the server and in the browser", () => {
    const server = renderToString(
      <SearchFilterPanel labels={labels} categories={[]} initialState={{}} />,
    );
    const { container } = render(
      <SearchFilterPanel labels={labels} categories={[]} initialState={{}} />,
    );
    const ids = Array.from(container.querySelectorAll("input[id]")).map((el) => el.id);
    expect(ids.length).toBeGreaterThan(0);
    for (const id of ids) expect(server).toContain(`id="${id}"`);
  });

  it("keeps ids unique when the drawer shows a second panel", () => {
    const { container } = render(
      <>
        <SearchFilterPanel labels={labels} categories={[]} initialState={{}} />
        <SearchFilterPanel
          labels={labels}
          categories={[]}
          initialState={{}}
          idPrefix="search-filters-drawer"
        />
      </>,
    );
    const ids = Array.from(container.querySelectorAll("[id]")).map((el) => el.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
