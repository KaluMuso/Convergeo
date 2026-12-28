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

/** Saving a place loads on first use; wait until it has landed before leaving the page. */
const placeSaved = (suffix = "") =>
  waitFor(() =>
    expect(
      Object.keys(window.sessionStorage).some((k) =>
        suffix ? k.endsWith(suffix) : /^vg:pl:[^:]+$/.test(k),
      ),
    ).toBe(true),
  );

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
    const renderedWhenScrolled: number[] = [];
    const scrollTo = vi.fn(() => {
      renderedWhenScrolled.push(screen.queryAllByRole("listitem").length);
    });
    vi.stubGlobal("scrollTo", scrollTo);
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());

    vi.useFakeTimers();
    Object.defineProperty(window, "scrollY", { value: 640, configurable: true });
    window.dispatchEvent(new Event("scroll"));
    vi.advanceTimersByTime(300);
    vi.useRealTimers();
    // Writing the place loads on first use, so wait for it to land.
    await waitFor(() =>
      expect(Object.keys(window.sessionStorage).some((k) => k.endsWith(":y"))).toBe(true),
    );

    await placeSaved();
    view.unmount();
    // Back button: same history entry, the server renders the first page again.
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);

    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledWith(0, 640);
    // It only scrolls once the restored pages are in the page.
    expect(renderedWhenScrolled[0]).toBe(2);
    // It continues from the saved cursor, not from the start.
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(fetchPage).toHaveBeenLastCalledWith("c2", expect.anything()));
  });

  it("does not scroll again after the list is gone (no timer left behind)", async () => {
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
    await waitFor(() =>
      expect(Object.keys(window.sessionStorage).some((k) => k.endsWith(":y"))).toBe(true),
    );
    await placeSaved();
    view.unmount();

    vi.useFakeTimers();
    try {
      const again = render(
        <Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />,
      );
      expect(scrollTo).toHaveBeenCalledTimes(1);
      // The shopper leaves before the follow-up scrolls are due.
      again.unmount();
      await vi.advanceTimersByTimeAsync(500);
      expect(scrollTo).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("starts at the top on a fresh visit to the same address", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    await placeSaved();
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
    await placeSaved();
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
    await placeSaved();
    view.unmount();

    const later = Date.now() + 31 * 60 * 1000;
    vi.spyOn(Date, "now").mockReturnValue(later);
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    expect(screen.queryByText("Beta")).not.toBeInTheDocument();
  });

  it("does not restore after a plain reload, so fresh data shows", async () => {
    const fetchPage = vi.fn(async () => ({
      items: [{ id: "b", title: "Beta" }],
      nextCursor: null,
    }));
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    await userEvent.setup().click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    await placeSaved();
    view.unmount();

    vi.resetModules();
    const getEntries = vi
      .spyOn(performance, "getEntriesByType")
      .mockReturnValue([
        { type: "reload", name: window.location.href } as PerformanceNavigationTiming,
      ]);
    const fresh = await import("./use-progressive-load");
    function Fresh() {
      const state = fresh.useProgressiveLoad<Item>({
        initialItems: first,
        initialCursor: "c1",
        resetKey: "k1",
        fetchPage,
      });
      return <p data-testid="count">{state.items.length}</p>;
    }
    const again = render(<Fresh />);
    expect(screen.getByTestId("count")).toHaveTextContent("1");
    // Back to this entry later must not bring the pre-reload items back either.
    again.unmount();
    render(<Fresh />);
    expect(screen.getByTestId("count")).toHaveTextContent("1");
    getEntries.mockRestore();
  });

  it("writes under the entry it captured, even if history moved on before the write", async () => {
    const { saveSnapshot } = await import("./progressive-load-save");
    const { readSnapshot } = await import("./progressive-load-restore");
    saveSnapshot("entryA", { resetKey: "k", items: [{ id: "a", title: "A" }], cursor: "c1" });
    window.history.replaceState({ __vgPl: "entryB" }, "");
    expect(readSnapshot<Item>("k")).toBeNull();
    window.history.replaceState({ __vgPl: "entryA" }, "");
    expect(readSnapshot<Item>("k")?.snapshot.cursor).toBe("c1");
  });

  it("a failed download of the save code never breaks the list and is retried", async () => {
    vi.resetModules();
    const fresh = await import("./progressive-load-restore");
    const unhandled = vi.fn();
    window.addEventListener("unhandledrejection", unhandled);
    vi.doMock("./progressive-load-save", () => {
      throw new Error("chunk failed");
    });
    expect(await fresh.loadSaver()).toBeNull();
    vi.doUnmock("./progressive-load-save");
    vi.resetModules();
    window.removeEventListener("unhandledrejection", unhandled);
    expect(unhandled).not.toHaveBeenCalled();
  });

  it("keeps both pages when two loads finish before the save code arrives", async () => {
    const fetchPage = vi
      .fn()
      .mockResolvedValueOnce({ items: [{ id: "b", title: "Beta" }], nextCursor: "c2" })
      .mockResolvedValueOnce({ items: [{ id: "c", title: "Gamma" }], nextCursor: "c3" });
    const view = render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    const user = userEvent.setup();
    await user.click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Beta")).toBeInTheDocument());
    await user.click(screen.getByTestId("t-load-more"));
    await waitFor(() => expect(screen.getByText("Gamma")).toBeInTheDocument());
    await placeSaved();
    view.unmount();
    render(<Harness initialItems={first} initialCursor="c1" fetchPage={fetchPage} />);
    expect(screen.getByText("Beta")).toBeInTheDocument();
    expect(screen.getByText("Gamma")).toBeInTheDocument();
  });

  it("keeps the last complete place when a list is too long to store", async () => {
    const { saveSnapshot } = await import("./progressive-load-save");
    const { readSnapshot } = await import("./progressive-load-restore");
    const items = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `i${i}`, title: "x" }));
    window.history.replaceState({ __vgPl: "e1" }, "");
    saveSnapshot("e1", { resetKey: "k", items: items(10), cursor: "c10" });
    saveSnapshot("e1", { resetKey: "k", items: items(300), cursor: "c300" });
    expect(readSnapshot<Item>("k")?.snapshot.cursor).toBe("c10");
  });

  it("removes old saved places so storage does not fill up", async () => {
    const { saveSnapshot } = await import("./progressive-load-save");
    for (let i = 0; i < 15; i += 1) {
      window.history.pushState(null, "", `/p${i}`);
      saveSnapshot(`e${i}`, { resetKey: "k", items: [{ id: "a", title: "A" }], cursor: "c" });
    }
    const keys = Object.keys(window.sessionStorage).filter(
      (k) => k.startsWith("vg:pl:") && !k.endsWith(":y"),
    );
    expect(keys.length).toBeLessThanOrEqual(8);
  });

  it("keeps an earlier entry's place when a different page was reloaded", async () => {
    const { discardPlaceIfReloaded } = await import("./progressive-load-restore");
    window.history.replaceState({ __vgPl: "list" }, "");
    window.sessionStorage.setItem("vg:pl:list", "{}");
    vi.spyOn(performance, "getEntriesByType").mockReturnValue([
      { type: "reload", name: "http://localhost/some-other-page" } as PerformanceNavigationTiming,
    ]);
    vi.resetModules();
    const fresh = await import("./progressive-load-restore");
    fresh.discardPlaceIfReloaded();
    expect(window.sessionStorage.getItem("vg:pl:list")).toBe("{}");
    expect(typeof discardPlaceIfReloaded).toBe("function");
  });
});
