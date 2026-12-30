// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { CategoryCatalogUnavailable } from "./category-catalog-unavailable";

afterEach(() => {
  cleanup();
});

const searchLabels = {
  title: "Search unavailable",
  body: "We could not load search results right now. Try again shortly, or browse categories.",
  retry: "Try again",
};

describe("CategoryCatalogUnavailable", () => {
  it("uses search-failure copy and links try again to the current category URL", () => {
    render(
      <CategoryCatalogUnavailable
        retryHref="/en/c/electronics?sort=price_asc"
        labels={searchLabels}
      />,
    );

    expect(screen.getByTestId("plp-unavailable")).toBeInTheDocument();
    expect(screen.getByText(searchLabels.title)).toBeInTheDocument();
    expect(screen.getByText(searchLabels.body)).toBeInTheDocument();
    expect(screen.getByTestId("plp-unavailable-retry")).toHaveAttribute(
      "href",
      "/en/c/electronics?sort=price_asc",
    );
  });
});
