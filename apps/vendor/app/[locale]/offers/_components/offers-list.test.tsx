import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const list = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../_lib/offers-client", () => ({
  createOffersClient: () => ({ list, archive: vi.fn() }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { OffersList } from "./offers-list";

afterEach(() => {
  cleanup();
  list.mockReset();
});

describe("OffersList", () => {
  it("shows an empty state when the vendor has no offers", async () => {
    list.mockResolvedValue({ items: [] });
    render(<OffersList locale="en" />);
    expect(await screen.findByTestId("offers-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.offers.emptyTitle")).toBeTruthy();
  });
});
