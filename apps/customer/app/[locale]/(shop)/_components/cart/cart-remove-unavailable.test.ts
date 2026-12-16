// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

import {
  removeUnavailableCartItems,
  resetCartClientForTests,
  setStoreStateForTests,
} from "./mini-cart-drawer";

vi.mock("@vergeo/auth/browser-client-lazy", () => ({
  getBrowserClient: vi.fn(async () => ({
    auth: { getSession: async () => ({ data: { session: null }, error: null }) },
  })),
}));
vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: vi.fn(() => "http://localhost:8000"),
}));

const cart = {
  cart_id: "cart-1",
  items: [],
  vendor_groups: [],
  subtotal_ngwee: 0,
  conflicts: [],
  notices: [],
};

function notFound() {
  return Response.json(
    { error: { code: "cart.item_not_found", message: "Cart item not found" } },
    { status: 404 },
  );
}

beforeEach(() => {
  resetCartClientForTests();
  setStoreStateForTests({ cart: null, notices: [], loading: false, loadError: false });
  vi.mocked(getApiBaseUrl).mockReturnValue("http://localhost:8000");
});

afterEach(async () => {
  await new Promise((resolve) => setTimeout(resolve, 10));
  resetCartClientForTests();
  vi.unstubAllGlobals();
});

function deletes(fetchMock: ReturnType<typeof vi.fn>) {
  return fetchMock.mock.calls
    .filter(([, init]) => init?.method === "DELETE")
    .map(([url]) => String(url).replace("http://localhost:8000", ""));
}

describe("removeUnavailableCartItems", () => {
  it("deletes only the given lines, once each, ignoring blanks and duplicates", async () => {
    const fetchMock = vi.fn(async () => Response.json(cart));
    vi.stubGlobal("fetch", fetchMock);
    await removeUnavailableCartItems(["b", " b ", "", "c"]);
    expect(deletes(fetchMock)).toEqual(["/cart/items/b", "/cart/items/c"]);
  });

  it("treats a line that is already gone (404 cart.item_not_found) as removed", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE" && url.endsWith("/cart/items/gone")) return notFound();
      return Response.json(cart);
    });
    vi.stubGlobal("fetch", fetchMock);
    await expect(removeUnavailableCartItems(["gone", "b"])).resolves.toBeTruthy();
    expect(deletes(fetchMock)).toEqual(["/cart/items/gone", "/cart/items/b"]);
  });

  it("surfaces any other failure and stops, so the buyer sees the error", async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE" && url.endsWith("/cart/items/a")) {
        return Response.json({ error: { code: "internal", message: "boom" } }, { status: 500 });
      }
      return Response.json(cart);
    });
    vi.stubGlobal("fetch", fetchMock);
    await expect(removeUnavailableCartItems(["a", "b"])).rejects.toMatchObject({
      code: "internal",
    });
    expect(deletes(fetchMock)).toEqual(["/cart/items/a"]);
  });

  it("with no ids, only refreshes and issues no DELETE", async () => {
    const fetchMock = vi.fn(async () => Response.json(cart));
    vi.stubGlobal("fetch", fetchMock);
    await removeUnavailableCartItems([]);
    expect(deletes(fetchMock)).toEqual([]);
  });
});
