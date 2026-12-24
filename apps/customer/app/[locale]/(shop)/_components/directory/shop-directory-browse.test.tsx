// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ShopDirectoryBrowse } from "./shop-directory-browse";

import type { ShopDirectoryVendor } from "./shop-directory-grid";

beforeEach(() => {
  window.sessionStorage.clear();
  window.history.replaceState(null, "");
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const vendor = (n: number): ShopDirectoryVendor => ({
  id: `v${n}`,
  slug: `shop-${n}`,
  displayName: `Shop ${n}`,
  logoUrl: null,
  coverUrl: null,
  preferredBadge: false,
  verified: false,
  landmark: null,
  categories: [],
  ratingCount: 0,
});

const wire = (n: number) => ({
  id: `v${n}`,
  slug: `shop-${n}`,
  display_name: `Shop ${n}`,
  logo_url: null,
  preferred_badge: false,
  verified: false,
  landmark: null,
  categories: [],
  rating_count: 0,
});

const props = {
  locale: "en",
  apiBaseUrl: "https://api.test",
  queryString: "q=phones&category=electronics",
  page: 1,
  pageSize: 2,
  gridLabels: {
    viewShop: "View shop",
    newShop: "New",
    foundingShop: "Founding",
    nearLandmark: "near {landmark}",
    defaultLocation: "Lusaka",
    verified: "Verified",
    preferred: "Preferred",
    categoryLabels: {},
  },
  productCount: { one: "{count} product", other: "{count} products" },
  controlLabels: {
    loadMore: "Load more",
    loading: "Loading…",
    moreLoaded: "{count} more shops loaded.",
    endOfResults: "That is every shop.",
    loadError: "Could not load more.",
    retry: "Try again",
  },
};

describe("ShopDirectoryBrowse", () => {
  it("asks for the next page with the same filters, then shows the end", async () => {
    const fetchMock = vi.fn(async (_url: string) =>
      Response.json({ items: [wire(3), wire(4)], total: 4, page: 2, page_size: 2 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(<ShopDirectoryBrowse {...props} initialVendors={[vendor(1), vendor(2)]} total={4} />);

    await userEvent.setup().click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getByText("Shop 4")).toBeInTheDocument());

    const url = new URL(String(fetchMock.mock.calls[0]![0]));
    expect(url.pathname).toBe("/directory");
    expect(url.searchParams.get("page")).toBe("2");
    expect(url.searchParams.get("page_size")).toBe("2");
    expect(url.searchParams.get("q")).toBe("phones");
    expect(url.searchParams.get("category")).toBe("electronics");
    expect(screen.getByText("That is every shop.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("does not repeat a shop that moved between pages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        Response.json({ items: [wire(2), wire(3)], total: 3, page: 2, page_size: 2 }),
      ),
    );
    render(<ShopDirectoryBrowse {...props} initialVendors={[vendor(1), vendor(2)]} total={3} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getByText("Shop 3")).toBeInTheDocument());
    expect(screen.getAllByText("Shop 2")).toHaveLength(1);
  });

  it("shows a retry button when loading fails, and retries the same page", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("nope", { status: 500 }))
      .mockResolvedValueOnce(Response.json({ items: [wire(3)], total: 3, page: 2, page_size: 2 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ShopDirectoryBrowse {...props} initialVendors={[vendor(1), vendor(2)]} total={3} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getByText("Could not load more.")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText("Shop 3")).toBeInTheDocument());
    expect(String(fetchMock.mock.calls[1]![0])).toContain("page=2");
  });

  it("looks finished with one shop: no button, no end line", () => {
    render(<ShopDirectoryBrowse {...props} initialVendors={[vendor(1)]} total={1} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText("That is every shop.")).not.toBeInTheDocument();
  });

  it("continues after the page it was opened on", async () => {
    const fetchMock = vi.fn(async (_url: string) =>
      Response.json({ items: [wire(5)], total: 5, page: 3, page_size: 2 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(
      <ShopDirectoryBrowse {...props} page={2} initialVendors={[vendor(3), vendor(4)]} total={5} />,
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() => expect(screen.getByText("Shop 5")).toBeInTheDocument());
    expect(String(fetchMock.mock.calls[0]![0])).toContain("page=3");
  });
});
