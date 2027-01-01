// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { OrderDetailView } from "./action-bar";

const ORDER_UUID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const SHORT_CODE = "AAAAAAAA";

const { request, sessionState } = vi.hoisted(() => ({
  request: vi.fn(),
  sessionState: {
    session: { access_token: "test-token", user: { id: "vendor-1" } } as {
      access_token: string;
      user: { id: string };
    } | null,
    loading: false,
  },
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => sessionState,
}));

vi.mock("@vergeo/config", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/config")>();
  return {
    ...actual,
    createApiClient: () => ({ request }),
  };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  sessionState.session = { access_token: "test-token", user: { id: "vendor-1" } };
  sessionState.loading = false;
});

function wrap(node: React.ReactNode) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{ vendor: vendorMessages, common: { "common.retry": "Retry" } }}
      timeZone="Africa/Lusaka"
    >
      {node}
    </NextIntlClientProvider>,
  );
}

describe("OrderDetailView heading", () => {
  it("prompts signed-out vendors to sign in", async () => {
    sessionState.session = null;
    wrap(<OrderDetailView orderId={ORDER_UUID} locale="bem" />);
    expect(await screen.findByTestId("order-detail-auth-required")).toBeVisible();
    expect(screen.getByText(vendorMessages.orders.errors.authRequired)).toBeVisible();
    const signIn = screen.getByTestId("order-detail-sign-in");
    expect(signIn).toHaveAttribute("href", "/bem/login");
    expect(signIn).toHaveTextContent(vendorMessages.orders.signIn);
    expect(request).not.toHaveBeenCalled();
  });

  it("shows the short order code in the page heading, not the full UUID", async () => {
    request.mockImplementation(async (path: string) => {
      if (path === `/vendor/orders/${ORDER_UUID}`) {
        return {
          id: ORDER_UUID,
          status: "placed",
          fulfilment: "delivery",
          cod: false,
          paid: true,
          delivery_fee_ngwee: 0,
          created_at: "2026-07-10T10:00:00Z",
          customer_id: "cust-1",
          items: [],
          timeline: [],
          available_actions: ["confirm"],
        };
      }
      throw new Error(`unexpected ${path}`);
    });

    wrap(<OrderDetailView orderId={ORDER_UUID} locale="en" />);

    const heading = await screen.findByTestId("vendor-order-heading");
    expect(heading).toHaveTextContent(`Order ${SHORT_CODE}`);
    expect(heading).not.toHaveTextContent(ORDER_UUID);
    expect(screen.queryByText(ORDER_UUID)).not.toBeInTheDocument();
  });

  it("keeps status on a separate badge row", async () => {
    request.mockResolvedValue({
      id: ORDER_UUID,
      status: "placed",
      fulfilment: "pickup",
      cod: true,
      paid: false,
      delivery_fee_ngwee: 0,
      created_at: "2026-07-10T10:00:00Z",
      customer_id: "cust-1",
      items: [],
      timeline: [],
      available_actions: ["confirm"],
    });

    wrap(<OrderDetailView orderId={ORDER_UUID} locale="en" />);

    await waitFor(() => {
      expect(screen.getByTestId("vendor-order-status")).toHaveAttribute("data-status", "placed");
    });
    expect(screen.getByTestId("vendor-order-status")).toHaveTextContent("Placed");
  });
});

describe("OrderDetailView cash orders", () => {
  const cashOrder = {
    id: ORDER_UUID,
    status: "shipped",
    fulfilment: "delivery",
    cod: true,
    paid: false,
    delivery_fee_ngwee: 3_000,
    created_at: "2026-07-10T10:00:00Z",
    customer_id: "cust-1",
    items: [{ id: "i1", title: "Pot", qty: 1, unit_price_ngwee: 7_500 }],
    timeline: [],
    available_actions: [],
  };

  it("tells a shop that delivers itself that it keeps the cash", async () => {
    request.mockResolvedValue({ ...cashOrder, shop_collects_cash: true });
    wrap(<OrderDetailView orderId={ORDER_UUID} locale="en" />);
    expect(await screen.findByText(/You keep that cash/)).toBeInTheDocument();
    expect(screen.getByTestId("vendor-order-cash-to-collect")).toHaveTextContent("K105.00");
  });

  it("claims nothing about who takes the cash when the API could not tell", async () => {
    request.mockResolvedValue({ ...cashOrder, shop_collects_cash: null });
    wrap(<OrderDetailView orderId={ORDER_UUID} locale="en" />);
    await screen.findByTestId("vendor-order-cod-explainer");
    expect(screen.queryByText(/You keep that cash/)).not.toBeInTheDocument();
    expect(screen.queryByText(/pays the rider/)).not.toBeInTheDocument();
  });

  it("asks nobody to collect cash on a cancelled order", async () => {
    request.mockResolvedValue({ ...cashOrder, status: "cancelled" });
    wrap(<OrderDetailView orderId={ORDER_UUID} locale="en" />);
    await screen.findByTestId("vendor-order-heading");
    expect(screen.queryByTestId("vendor-order-cash-to-collect")).not.toBeInTheDocument();
    expect(screen.queryByTestId("vendor-order-cod-explainer")).not.toBeInTheDocument();
  });
});
