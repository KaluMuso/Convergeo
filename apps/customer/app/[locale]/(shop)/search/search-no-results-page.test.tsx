// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { resolveSearchPageView } from "../_components/search/search-view";
import { ZeroResults } from "../_components/search/zero-results";

import type { SearchResponse } from "../_components/search/results-tabs";

afterEach(() => {
  cleanup();
});

const emptyResponse: SearchResponse = {
  query: "zzzzmadeupfixture999",
  expanded_query: "zzzzmadeupfixture999",
  page: 1,
  page_size: 20,
  total: 0,
  results: [],
  degraded: false,
};

const zeroLabels = {
  title: 'No results for "{query}"',
  body: "Check the spelling or try a more general word.",
  suggestionsTitle: "Try searching for",
  categoriesTitle: "Browse categories",
  suggestionTerms: ["phones"],
  categories: [{ key: "electronics", href: "/en/c/electronics", label: "Electronics" }],
  askVergeoTitle: "Ask Convergeo",
  askVergeoTeaser: "Not sure what to search?",
  askVergeoSlotLabel: "Ask",
};

describe("search no-results page", () => {
  it("renders the zero-results panel when the API returns an empty hit list", () => {
    const view = resolveSearchPageView({
      normalized: { status: "ok", query: "zzzzmadeupfixture999" },
      kind: "all",
      searchResponse: emptyResponse,
      tabCounts: { all: 0, products: 0, services: 0, events: 0, vendors: 0 },
    });
    expect(view.status).toBe("zero");
    if (view.status !== "zero") {
      return;
    }

    render(
      <ZeroResults
        query={view.query}
        locale="en"
        showAskVergeo={false}
        labels={{
          ...zeroLabels,
          title: zeroLabels.title.replace("{query}", view.query),
        }}
      />,
    );

    expect(screen.getByTestId("search-zero-results")).toBeInTheDocument();
    expect(screen.getByText('No results for "zzzzmadeupfixture999"')).toBeInTheDocument();
    expect(screen.getByTestId("search-zero-results-body")).toHaveTextContent("Check the spelling");
  });
});
