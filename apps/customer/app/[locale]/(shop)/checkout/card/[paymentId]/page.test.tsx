import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import CardCheckoutPage from "./page";

const request = vi.fn();
let query = "";
const session = { access_token: "t" };

vi.mock("@vergeo/config", async (original) => ({
  ...(await original<object>()),
  createApiClient: () => ({ request }),
}));
vi.mock("../../../../../../lib/api-base-url", () => ({
  resolveApiBaseUrl: () => "https://api.test",
}));
vi.mock("../../../../../../lib/customer-session", () => ({
  useSession: () => ({ session, loading: false }),
}));
vi.mock("next/navigation", () => {
  const params = { locale: "en", paymentId: "pay-1" };
  const searches = new Map<string, URLSearchParams>();
  return {
    useParams: () => params,
    // The same object for the same address, like the real hook.
    useSearchParams: () => {
      const known = searches.get(query) ?? new URLSearchParams(query);
      searches.set(query, known);
      return known;
    },
  };
});
vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));

const verified = (orderKept?: boolean) => ({
  payment_id: "pay-1",
  checkout_group_id: "g",
  status: "failed",
  verified: false,
  order_confirmed: false,
  retry_checkout: true,
  ...(orderKept === undefined ? {} : { order_kept: orderKept }),
});

const retryHref = async () =>
  (await screen.findByRole("link", { name: "retryPayment" })).getAttribute("href");

describe("card payment that did not go through", () => {
  beforeEach(() => {
    request.mockReset();
    query = "status=failed";
  });
  afterEach(cleanup);

  it.each([
    [true, "/en/account/orders/to-pay"],
    [false, "/en/checkout"],
    [undefined, "/en/checkout"],
  ])("declined with order_kept=%s sends the buyer to %s", async (kept, href) => {
    request.mockResolvedValue(verified(kept));
    render(<CardCheckoutPage />);
    expect(await retryHref()).toBe(href);
  });

  it.each([
    [true, "/en/account/orders/to-pay"],
    [false, "/en/checkout"],
  ])("a check that fails asks if the order is kept (%s)", async (kept, href) => {
    request.mockImplementation((path: string) =>
      path === "/payments/status?payment=pay-1"
        ? Promise.resolve({ order_kept: kept })
        : Promise.reject(new Error("offline")),
    );
    render(<CardCheckoutPage />);
    await waitFor(() => expect(request).toHaveBeenCalledWith("/payments/status?payment=pay-1"));
    await waitFor(async () => expect(await retryHref()).toBe(href));
  });

  it("a payment opened from To pay goes back there without asking", async () => {
    query = "status=failed&kept=1";
    request.mockRejectedValue(new Error("offline"));
    render(<CardCheckoutPage />);
    expect(await retryHref()).toBe("/en/account/orders/to-pay");
    expect(request).toHaveBeenCalledTimes(1);
  });
});
