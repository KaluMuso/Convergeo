// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { push, searchParams } = vi.hoisted(() => {
  const searchParams = new URLSearchParams();
  return {
    push: vi.fn(),
    searchParams,
  };
});

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  usePathname: () => "/en/vendors",
  useSearchParams: () => searchParams,
}));

import { FilterBar } from "./filter-bar";

const labels = {
  heading: "Filters",
  searchPlaceholder: "Search shops",
  category: "Category",
  location: "Location",
  badges: "Badges",
  allCategories: "All categories",
  allLocations: "All locations",
  preferred: "Preferred shop",
  verified: "Verified",
  clear: "Clear filters",
};

const categoryOptions = [{ value: "electronics", label: "Electronics (3)" }];
const locationOptions = [{ value: "lusaka", label: "Lusaka (5)" }];

function renderBar(
  overrides: Partial<{
    initialQuery: string;
    initialCategory: string;
    initialLocation: string;
    initialBadges: string[];
  }> = {},
) {
  return render(
    <FilterBar
      locale="en"
      categoryOptions={categoryOptions}
      locationOptions={locationOptions}
      labels={labels}
      initialQuery=""
      initialCategory=""
      initialLocation=""
      initialBadges={[]}
      {...overrides}
    />,
  );
}

afterEach(() => {
  cleanup();
  push.mockReset();
  searchParams.forEach((_value, key) => {
    searchParams.delete(key);
  });
  vi.useRealTimers();
});

describe("FilterBar", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("debounces search input before updating the URL", () => {
    renderBar();
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "phone" } });
    expect(push).not.toHaveBeenCalled();
    vi.advanceTimersByTime(350);
    expect(push).toHaveBeenCalledWith("/en/vendors?q=phone");
  });

  it("applies category and badge chips on change", () => {
    renderBar();
    fireEvent.change(screen.getByRole("combobox", { name: "Category" }), {
      target: { value: "electronics" },
    });
    expect(push).toHaveBeenCalledWith("/en/vendors?category=electronics");

    fireEvent.click(screen.getByRole("button", { name: "Verified" }));
    expect(push).toHaveBeenLastCalledWith("/en/vendors?category=electronics&badges=verified");
  });

  it("reflects updated initial filters when the URL changes (back/forward)", () => {
    const view = renderBar({ initialBadges: [] });
    expect(screen.getByRole("button", { name: "Verified" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );

    view.rerender(
      <FilterBar
        locale="en"
        categoryOptions={categoryOptions}
        locationOptions={locationOptions}
        labels={labels}
        initialQuery="bike"
        initialCategory="electronics"
        initialLocation="lusaka"
        initialBadges={["verified", "preferred"]}
      />,
    );

    expect(screen.getByRole("searchbox")).toHaveValue("bike");
    expect(screen.getByRole("combobox", { name: "Category" })).toHaveValue("electronics");
    expect(screen.getByRole("combobox", { name: "Location" })).toHaveValue("lusaka");
    expect(screen.getByRole("button", { name: "Verified" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Preferred shop" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });
});
