// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ToastProvider } from "@vergeo/ui/src/toast";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  resetWishlistStoreForTests,
  WISHLIST_STORAGE_KEY,
} from "../../../../../lib/wishlist-local";

import { SaveButton } from "./save-button";

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  resetWishlistStoreForTests();
});

const labels = {
  addLabel: "Save",
  removeLabel: "Unsave",
  savedAnnounceLabel: "Saved",
};

describe("SaveButton", () => {
  it("toggles aria-pressed and stores service kind", async () => {
    render(
      <ToastProvider copy={{ wishlistAdded: "Saved", wishlistRemoved: "Removed" }}>
        <SaveButton slug="plumber-lusaka" kind="service" {...labels} />
      </ToastProvider>,
    );
    const button = screen.getByTestId("value-save-button");
    expect(button).toHaveAttribute("aria-pressed", "false");
    await act(async () => {
      fireEvent.click(button);
    });
    expect(button).toHaveAttribute("aria-pressed", "true");
    const stored = JSON.parse(window.localStorage.getItem(WISHLIST_STORAGE_KEY) ?? "[]") as Array<{
      slug: string;
      kind: string;
    }>;
    expect(stored[0]).toMatchObject({
      slug: "plumber-lusaka",
      kind: "service",
    });
  });
});

vi.mock("../../../../../lib/pilot-hide-context", () => ({
  usePilotHideConfig: () => ({ wishlist: true }),
}));
