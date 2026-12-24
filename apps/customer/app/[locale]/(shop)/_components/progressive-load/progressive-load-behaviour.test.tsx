// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ProgressiveLoadControls } from "./progressive-load-controls";
import { useProgressiveLoad, type ProgressivePage } from "./use-progressive-load";

type Item = { id: string; title: string };

const labels = {
  loadMore: "Load more",
  loading: "Loading…",
  moreLoaded: "{count} more results loaded.",
  endOfResults: "End of results",
  loadError: "Couldn’t load more results.",
  retry: "Retry",
};

function Harness({
  initialItems,
  initialCursor,
  fetchPage,
  resetKey = "k1",
  maxAutoLoads,
}: {
  initialItems: Item[];
  initialCursor: string | null;
  fetchPage: (cursor: string, signal: AbortSignal) => Promise<ProgressivePage<Item>>;
  resetKey?: string;
  maxAutoLoads?: number;
}) {
  const state = useProgressiveLoad<Item>({
    initialItems,
    initialCursor,
    resetKey,
    fetchPage,
    maxAutoLoads,
  });
  return (
    <div>
      <ul data-testid="items">
        {state.items.map((item) => (
          <li key={item.id}>{item.title}</li>
        ))}
      </ul>
      <ProgressiveLoadControls
        status={state.status}
        hasMore={state.hasMore}
        lastAppendedCount={state.lastAppendedCount}
        hasLoadedMore={state.hasLoadedMore}
        labels={labels}
        onLoadMore={state.loadMore}
        sentinelRef={state.sentinelRef}
        testIdPrefix="t"
      />
    </div>
  );
}

const first: Item[] = [{ id: "a", title: "Alpha" }];

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("auto loading", () => {
  it("stops scrolling in new pages after the cap so the footer stays reachable", async () => {
    const callbacks: Array<(entries: Array<{ isIntersecting: boolean }>) => void> = [];
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(cb: (entries: Array<{ isIntersecting: boolean }>) => void) {
          callbacks.push(cb);
        }
        observe() {}
        disconnect() {}
      },
    );
    let n = 0;
    const fetchPage = vi.fn(async (): Promise<ProgressivePage<Item>> => {
      n += 1;
      return { items: [{ id: `p${n}`, title: `Page ${n}` }], nextCursor: `c${n + 1}` };
    });

    render(
      <Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} maxAutoLoads={2} />,
    );

    for (let round = 0; round < 4; round += 1) {
      const cb = callbacks[callbacks.length - 1]!;
      await act(async () => {
        cb([{ isIntersecting: false }]);
        cb([{ isIntersecting: true }]);
      });
      await waitFor(() => expect(screen.queryByText("Loading…")).not.toBeInTheDocument());
    }

    expect(fetchPage).toHaveBeenCalledTimes(2);
    // The button still works after the cap.
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(fetchPage).toHaveBeenCalledTimes(3));
  });
});

describe("single short page", () => {
  it("shows no end line and no button when everything fits on the first page", () => {
    render(<Harness initialItems={first} initialCursor={null} fetchPage={vi.fn()} />);
    expect(screen.queryByTestId("t-end-of-results")).not.toBeInTheDocument();
    expect(screen.queryByTestId("t-load-more")).not.toBeInTheDocument();
  });

  it("shows the end line once an extra page was added", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByTestId("t-end-of-results")).toBeInTheDocument());
  });
});

describe("keeping the place for the Back button", () => {
  it("brings back loaded pages and scroll position on the same history entry", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: "c2",
    }));
    const scrollTo = vi.fn();
    vi.stubGlobal("scrollTo", scrollTo);
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());

    vi.useFakeTimers();
    Object.defineProperty(window, "scrollY", { value: 640, configurable: true });
    window.dispatchEvent(new Event("scroll"));
    vi.advanceTimersByTime(300);
    vi.useRealTimers();

    view.unmount();
    // Back button: same history entry, the server renders the first page again.
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);

    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledWith(0, 640);
    // It continues from the saved cursor, not from the start.
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(fetchPage).toHaveBeenLastCalledWith("c2", expect.anything()));
  });

  it("starts at the top on a fresh visit to the same address", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    view.unmount();

    // A new history entry has no saved place.
    window.history.pushState(null, "", "/again");
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    expect(screen.queryByText("Beta")).not.toBeInTheDocument();
  });

  it("ignores a saved place when the filters changed", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    view.unmount();

    render(
      <Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} resetKey="other" />,
    );
    expect(screen.queryByText("Beta")).not.toBeInTheDocument();
  });

  it("ignores a saved place older than 30 minutes", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    view.unmount();

    const later = Date.now() + 31 * 60 * 1000;
    vi.spyOn(Date, "now").mockReturnValue(later);
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    expect(screen.queryByText("Beta")).not.toBeInTheDocument();
  });
});
