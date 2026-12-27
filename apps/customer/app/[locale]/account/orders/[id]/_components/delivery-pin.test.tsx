// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import orders from "../../../../../../../../packages/i18n/messages/en/orders.json";

import { DeliveryPinBlock } from "./delivery-pin";

const mocks = vi.hoisted(() => ({
  request: vi.fn(),
  tokens: [] as Array<string | null>,
  auth: { session: { access_token: "live-token" } as { access_token: string } | null },
}));

vi.mock("@vergeo/config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@vergeo/config")>()),
  createApiClient: ({ getToken }: { getToken: () => string | null }) => ({
    request: (...args: unknown[]) => {
      mocks.tokens.push(getToken());
      return mocks.request(...args);
    },
  }),
}));
vi.mock("../../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: mocks.auth.session, loading: false }),
}));

const labels = orders.deliveryPin;
const show = () => fireEvent.click(screen.getByRole("button", { name: labels.show }));

beforeEach(() => {
  mocks.auth.session = { access_token: "live-token" };
  mocks.tokens.length = 0;
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("DeliveryPinBlock", () => {
  it("does not fetch or show the PIN until the buyer taps, and can hide it again", async () => {
    mocks.request.mockResolvedValue({ pin: "4821" });
    render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    expect(mocks.request).not.toHaveBeenCalled();

    show();
    expect(await screen.findByText("4821")).toHaveAccessibleName("Your delivery PIN is 4 8 2 1");
    expect(mocks.request).toHaveBeenCalledWith("/account/orders/order-1/delivery-pin", {
      cache: "no-store",
    });
    expect(mocks.tokens).toEqual(["live-token"]);

    fireEvent.click(screen.getByRole("button", { name: labels.hide }));
    expect(screen.queryByText("4821")).toBeNull();
  });

  it("offers another try when the PIN cannot be loaded", async () => {
    mocks.request.mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ pin: "0007" });
    render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    expect(await screen.findByText(labels.error)).toBeInTheDocument();
    show();
    expect(await screen.findByText("0007")).toBeInTheDocument();
    expect(screen.queryByText(labels.error)).toBeNull();
  });

  it("says so when the order was delivered in the meantime", async () => {
    mocks.request.mockResolvedValue({ pin: null });
    render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    expect(await screen.findByText(labels.gone)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says the PIN no longer works after too many wrong tries, with no PIN to show", async () => {
    mocks.request.mockResolvedValue({ pin: null, needs_review: true });
    render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    expect(await screen.findByText(labels.needsReview)).toBeInTheDocument();
    expect(screen.queryByText(labels.gone)).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("takes a shown PIN off the screen when the page refreshes and the PIN is dead", async () => {
    mocks.request.mockResolvedValue({ pin: "4821" });
    const view = render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    await screen.findByText("4821");
    view.rerender(<DeliveryPinBlock orderId="order-1" labels={labels} needsReview />);
    expect(screen.queryByText("4821")).toBeNull();
    expect(screen.queryByText(labels.body)).toBeNull();
    expect(screen.getByText(labels.needsReview)).toBeInTheDocument();
  });

  it("takes the PIN off the screen when the buyer signs out", async () => {
    mocks.request.mockResolvedValue({ pin: "4821" });
    const view = render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    await screen.findByText("4821");
    mocks.auth.session = null;
    view.rerender(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    await waitFor(() => expect(screen.queryByText("4821")).toBeNull());
  });

  it("hides the PIN again when the buyer leaves the page", async () => {
    mocks.request.mockResolvedValue({ pin: "4821" });
    render(<DeliveryPinBlock orderId="order-1" labels={labels} />);
    show();
    await screen.findByText("4821");
    fireEvent(window, new Event("pagehide"));
    expect(screen.queryByText("4821")).toBeNull();
    expect(screen.getByRole("button", { name: labels.show })).toBeInTheDocument();
  });
});
