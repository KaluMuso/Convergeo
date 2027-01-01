import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";

import {
  upsertWishlistLocal,
  listWishlistSlugs,
  resetWishlistStoreForTests,
} from "../../../../../lib/wishlist-local";

import { SavedItemsPanel, type SavedItemsLabels } from "./saved-items-panel";
const add = vi.hoisted(() => vi.fn());
vi.mock("../../_components/cart/mini-cart-drawer", () => ({
  addCartItem: add,
}));
vi.mock("../../../../../lib/engagement-api", () => ({
  syncWishlistWithServer: vi.fn(),
}));
const labels = {
  moveToCart: "Move",
  removeLabel: "Remove {name}",
  fromPrice: "From {price}",
  outOfStock: "Sold",
  unavailable: "Gone",
  loadError: "Error",
  emptyTitle: "Empty",
  viewProduct: "View",
} as SavedItemsLabels;
afterEach(() => {
  cleanup();
  localStorage.clear();
  resetWishlistStoreForTests();
  vi.unstubAllGlobals();
  add.mockReset();
});
async function show(overrides: object = {}, status = 200) {
  upsertWishlistLocal({ slug: "phone" });
  const listing = { id: "l", in_stock: true, price_ngwee: 10000, ...overrides };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({ id: "p", name: "Phone", listings: [listing] }, { status })),
  );
  render(<SavedItemsPanel locale="en" labels={labels} signedIn={false} />);
  await screen.findByText(status === 404 ? "Gone" : "Phone");
  return listing;
}
it("removes only after moving to cart", async () => {
  add.mockResolvedValue({});
  await show();
  fireEvent.click(screen.getByText("Move"));
  await waitFor(() => expect(listWishlistSlugs()).toEqual([]));
  expect(add).toHaveBeenCalledWith("l", 1);
});
it("keeps a failed move saved", async () => {
  add.mockRejectedValue(new Error());
  await show();
  fireEvent.click(screen.getByText("Move"));
  await screen.findByRole("alert");
  expect(listWishlistSlugs()).toEqual(["phone"]);
});
it("refreshes changed prices before committing", async () => {
  const listing = await show();
  listing.price_ngwee = 20000;
  add.mockResolvedValue({});
  fireEvent.click(screen.getByText("Move"));
  await screen.findByText(/From .*200/);
  expect(add).not.toHaveBeenCalled();
});
it("sends required option selection to the product", async () => {
  await show({ variants: [{ id: "v" }] });
  expect(screen.queryByText("Move")).toBeNull();
});
it("blocks a sold out item", async () => {
  await show({ in_stock: false });
  expect(screen.queryByText("Move")).toBeNull();
  screen.getByText("Sold");
});
it("can remove a deleted product", async () => {
  await show({}, 404);
  fireEvent.click(screen.getByLabelText("Remove phone"));
  expect(listWishlistSlugs()).toEqual([]);
});

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

it("stops a move when the last unit sells after viewing", async () => {
  const listing = await show();
  listing.in_stock = false;
  fireEvent.click(screen.getByText("Move"));
  await screen.findByText("Sold");
  expect(add).not.toHaveBeenCalled();
  expect(listWishlistSlugs()).toEqual(["phone"]);
});
