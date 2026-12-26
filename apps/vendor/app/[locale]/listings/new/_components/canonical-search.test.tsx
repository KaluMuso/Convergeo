// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CanonicalSearch } from "./canonical-search";

const labels = {
  placeholder: "Search",
  searching: "Searching",
  empty: "Nothing matched",
  failed: "Search failed",
  hint: "hint",
};

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function type(suggestProducts: () => Promise<unknown>) {
  vi.useFakeTimers();
  render(
    <CanonicalSearch
      client={{ suggestProducts } as never}
      selectedId={null}
      onSelect={() => undefined}
      labels={labels}
    />,
  );
  fireEvent.change(screen.getByPlaceholderText("Search"), { target: { value: "kettle" } });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(400);
  });
}

describe("CanonicalSearch", () => {
  it("says the search failed, not that nothing matched, when the request fails", async () => {
    await type(() => Promise.reject(new Error("offline")));
    expect(screen.getByRole("alert")).toHaveTextContent("Search failed");
    expect(screen.queryByText("Nothing matched")).not.toBeInTheDocument();
  });

  it("still says nothing matched when the search worked and found nothing", async () => {
    await type(() => Promise.resolve([]));
    expect(screen.getByText("Nothing matched")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
