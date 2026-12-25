import { render } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { FacetPanel, type FacetPanelLabels } from "./facet-panel";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  usePathname: () => "/en/c/all",
  useSearchParams: () => new URLSearchParams(),
}));

const labels: FacetPanelLabels = {
  heading: "Filters",
  price: "Price",
  minPrice: "Min",
  maxPrice: "Max",
  condition: "Condition",
  conditionNew: "New",
  conditionRefurbished: "Refurbished",
  conditionUsed: "Used",
  availability: "Availability",
  inStock: "In stock",
  outOfStock: "Out of stock",
  rating: "Rating",
  rating4Plus: "4+",
  rating3Plus: "3+",
  location: "Location",
  radiusKm: "Radius",
  apply: "Apply",
  clear: "Clear",
};
const facets = { condition: [], availability: [], rating: [] };
const initialState = { condition: [], availability: [] };

describe("FacetPanel field ids", () => {
  it("renders the same price field ids on the server and in the browser", () => {
    const server = renderToString(
      <FacetPanel labels={labels} facets={facets} initialState={initialState} />,
    );
    const { container } = render(
      <FacetPanel labels={labels} facets={facets} initialState={initialState} />,
    );
    const clientIds = Array.from(container.querySelectorAll("input[id]")).map((el) => el.id);
    expect(clientIds.length).toBeGreaterThan(0);
    for (const id of clientIds) {
      expect(server).toContain(`id="${id}"`);
    }
  });

  it("keeps ids unique when the mobile drawer shows a second panel", () => {
    const { container } = render(
      <>
        <FacetPanel labels={labels} facets={facets} initialState={initialState} />
        <FacetPanel
          labels={labels}
          facets={facets}
          initialState={initialState}
          idPrefix="plp-facets-drawer"
        />
      </>,
    );
    const ids = Array.from(container.querySelectorAll("[id]")).map((el) => el.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});
