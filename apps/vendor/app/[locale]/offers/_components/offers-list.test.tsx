import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const list = vi.fn();
const archive = vi.fn();
let mockSession: { access_token: string } | null = { access_token: "token" };

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mockSession, loading: false }),
}));
vi.mock("../_lib/offers-client", () => ({
  createOffersClient: () => ({ list, archive }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));

import { OffersList } from "./offers-list";

afterEach(() => {
  cleanup();
  list.mockReset();
  archive.mockReset();
  mockSession = { access_token: "token" };
});

describe("OffersList", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    list.mockRejectedValueOnce(new Error("network"));
    list.mockResolvedValueOnce({ items: [] });
    render(<OffersList locale="en" />);
    expect(await screen.findByTestId("offers-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("offers-error-state-retry"));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("offers-empty-state")).toBeTruthy();
  });

  it("does not show the empty state while retrying after a load failure", async () => {
    const user = userEvent.setup();
    let resolveRetry: (value: { items: [] }) => void = () => {};
    list.mockRejectedValueOnce(new Error("network"));
    list.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveRetry = resolve;
        }),
    );
    render(<OffersList locale="en" />);
    await screen.findByTestId("offers-error-state");
    await user.click(screen.getByTestId("offers-error-state-retry"));
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId("offers-empty-state")).toBeNull();
    resolveRetry({ items: [] });
    expect(await screen.findByTestId("offers-empty-state")).toBeTruthy();
  });

  it("shows action errors without replacing the list", async () => {
    const user = userEvent.setup();
    archive.mockRejectedValueOnce(new Error("fail"));
    list.mockResolvedValue({
      items: [
        {
          id: "off-1",
          title: "Deal",
          offer_type: "bxgy",
          status: "draft",
          live: false,
          buy_qty: 1,
          get_qty: 1,
          paused_by_admin: false,
          cart_applicable: true,
          gift_stock_total: null,
        },
      ],
    });
    render(<OffersList locale="en" />);
    await screen.findByTestId("offer-row-off-1");
    await user.click(screen.getByText("vendor.offers.list.archive"));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("vendor.offers.errors.saveFailed");
  });

  it("prompts signed-out vendors to sign in", async () => {
    mockSession = null;
    render(<OffersList locale="bem" />);
    const signIn = await screen.findByTestId("offers-sign-in");
    expect(signIn.getAttribute("href")).toBe("/bem/login");
  });

  it("shows an empty state when the vendor has no offers", async () => {
    list.mockResolvedValue({ items: [] });
    render(<OffersList locale="en" />);
    expect(await screen.findByTestId("offers-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.offers.emptyTitle")).toBeTruthy();
  });
});
