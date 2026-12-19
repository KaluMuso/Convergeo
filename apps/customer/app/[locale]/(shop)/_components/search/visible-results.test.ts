import { describe, expect, it } from "vitest";

import { withVisibleResults } from "./visible-results";

import type { SearchHit, SearchResponse } from "./results-tabs";

const hit = (id: string, entity_kind: string): SearchHit => ({
  id,
  entity_kind,
  entity_id: id,
  title: id,
  body: null,
  category_path: null,
  price_min_ngwee: null,
  price_max_ngwee: null,
  lat: null,
  lng: null,
  locale_terms: null,
  boost_signals: {},
  rrf_score: 1,
});

const response = (results: SearchHit[], total: number): SearchResponse => ({
  query: "q",
  expanded_query: "q",
  page: 1,
  page_size: 20,
  total,
  results,
  degraded: false,
});

const closed = { services: false, events: false };

describe("withVisibleResults", () => {
  it("falls through to zero results when only closed verticals match", () => {
    const out = withVisibleResults(response([hit("s1", "service")], 1), closed, {
      all: 0,
      products: 0,
      services: 0,
      events: 0,
      vendors: 0,
    });
    expect(out.results).toEqual([]);
    expect(out.total).toBe(0);
  });

  it("uses the visible all-count from the kind totals when present", () => {
    const tabCounts = { all: 2, products: 2, services: 0, events: 0, vendors: 0 };
    const out = withVisibleResults(
      response([hit("p1", "product"), hit("s1", "service"), hit("p2", "product")], 3),
      closed,
      tabCounts,
      true,
    );
    expect(out.results.map((r) => r.id)).toEqual(["p1", "p2"]);
    expect(out.total).toBe(2);
  });

  it("keeps the API's filtered total for a selected kind or filters", () => {
    const tabCounts = { all: 40, products: 40, services: 0, events: 0, vendors: 0 };
    const out = withVisibleResults(
      response([hit("p1", "product"), hit("s1", "service")], 5),
      closed,
      tabCounts,
      false,
    );
    expect(out.total).toBe(4);
  });

  it("subtracts removed hits when no kind totals are available (later pages)", () => {
    const out = withVisibleResults(
      response([hit("p1", "product"), hit("e1", "event")], 10),
      closed,
      null,
    );
    expect(out.total).toBe(9);
  });

  it("keeps everything when the verticals are open", () => {
    const out = withVisibleResults(
      response([hit("s1", "service")], 1),
      { services: true, events: true },
      null,
    );
    expect(out.results).toHaveLength(1);
    expect(out.total).toBe(1);
  });
});
