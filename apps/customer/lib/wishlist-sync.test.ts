import { beforeEach, afterEach, expect, it, vi } from "vitest";

import { syncWishlistWithServer as sync } from "./engagement-api";
import {
  listWishlistSlugs,
  upsertWishlistLocal,
  removeWishlistLocal,
  resetWishlistStoreForTests,
} from "./wishlist-local";

let user: string | null;
let ids: string[];
let fail: boolean;
let writes: number;
vi.mock("@vergeo/auth/browser-client", () => ({
  createBrowserClient: () => ({
    auth: {
      getSession: async () => ({
        data: {
          session: user ? { access_token: user, user: { id: user } } : null,
        },
      }),
    },
  }),
}));
beforeEach(() => {
  localStorage.clear();
  resetWishlistStoreForTests();
  user = "alice";
  ids = ["a"];
  fail = false;
  writes = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/products/b")) return Response.json({ id: "b" });
      if (init.method === "PUT") {
        writes++;
        if (fail) return new Response(null, { status: 503 });
        ids = JSON.parse(String(init.body)).product_ids;
      }
      return Response.json({
        items: ids.map((id) => ({
          product_id: id,
          slug: id,
          created_at: "2026-01-01",
        })),
      });
    }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  resetWishlistStoreForTests();
});
it("merges a guest search slug on sign-in", async () => {
  user = null;
  upsertWishlistLocal({ slug: "b" });
  await sync();
  user = "alice";
  await sync();
  expect(ids.sort()).toEqual(["a", "b"]);
});
it("does not replace the account list on a read", async () => {
  await sync();
  expect(writes).toBe(0);
});
it("removes locally deleted products without losing a second phone's addition", async () => {
  await sync();
  removeWishlistLocal({ slug: "a" });
  ids.push("b");
  await sync();
  expect(ids).toEqual(["b"]);
});
it("accepts another phone's deletion", async () => {
  await sync();
  ids = [];
  await sync();
  expect(listWishlistSlugs()).toEqual([]);
});
it("retains pending saves across failed writes", async () => {
  fail = true;
  upsertWishlistLocal({ slug: "b", productId: "b" });
  await sync();
  expect(listWishlistSlugs()).toContain("b");
  fail = false;
  await sync();
  expect(ids).toContain("b");
});
it("does not copy a previous account to the next account", async () => {
  await sync();
  user = "bob";
  ids = [];
  await sync();
  expect(ids).toEqual([]);
  expect(listWishlistSlugs()).toEqual([]);
});

it("keeps remote additions when the user edits during a write", async () => {
  await sync();
  ids.push("other");
  upsertWishlistLocal({ slug: "b", productId: "b" });
  const fetchOriginal = fetch;
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (init.method === "PUT") removeWishlistLocal({ slug: "a" });
    return fetchOriginal(url, init);
  });
  await sync();
  await sync();
  expect(ids.sort()).toEqual(["b", "other"]);
});
