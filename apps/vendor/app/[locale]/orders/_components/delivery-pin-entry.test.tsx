// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { OrderDetailView } from "./action-bar";
import { DeliveryPinEntry, type DeliveryPinState } from "./delivery-pin-entry";

const ORDER_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const { request } = vi.hoisted(() => ({ request: vi.fn() }));

vi.mock("@vergeo/auth/use-session", () => {
  const value = { session: { access_token: "t", user: { id: "v" } }, loading: false };
  return { useSession: () => value };
});
vi.mock("@vergeo/config", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@vergeo/config")>()),
  createApiClient: () => ({ request }),
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

function wrap(node: React.ReactNode) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{ vendor, common: { "common.retry": "Retry" } }}
      timeZone="Africa/Lusaka"
    >
      {node}
    </NextIntlClientProvider>,
  );
}

function enter(pin: string) {
  fireEvent.change(screen.getByTestId("vendor-delivery-pin-input"), { target: { value: pin } });
  fireEvent.click(screen.getByTestId("vendor-delivery-pin-submit"));
}

const apiError = (code: string, status: number, details = {}) =>
  new ApiError(code, "server text", { status, details });

describe("DeliveryPinEntry", () => {
  it("sends the PIN and reports the delivery", async () => {
    request.mockResolvedValue({ order_id: ORDER_ID, status: "delivered" });
    const onDelivered = vi.fn();
    wrap(
      <DeliveryPinEntry
        orderId={ORDER_ID}
        state="open"
        onDelivered={onDelivered}
        onStale={vi.fn()}
      />,
    );
    enter("48 21x9");
    await waitFor(() => expect(onDelivered).toHaveBeenCalledOnce());
    expect(request).toHaveBeenCalledWith(`/vendor/orders/${ORDER_ID}/delivered`, {
      method: "POST",
      body: JSON.stringify({ pin: "4821" }),
    });
  });

  it("never spends a try on a PIN that is too short", () => {
    wrap(
      <DeliveryPinEntry orderId={ORDER_ID} state="open" onDelivered={vi.fn()} onStale={vi.fn()} />,
    );
    enter("48");
    expect(screen.getByText("Enter all 4 digits.")).toBeInTheDocument();
    expect(request).not.toHaveBeenCalled();
  });

  it.each([
    [apiError("delivery_pin_invalid", 422, { attempts_remaining: 1 }), /You have 1 try left/],
    [apiError("delivery_pin_invalid", 422, { attempts_remaining: 3 }), /You have 3 tries left/],
    [apiError("delivery_pin_locked", 429, { retry_after: 841 }), /Try again in 15 minutes/],
    [apiError("order_invalid_transition", 409), /You can't do that now/],
    [apiError("delivery_by_courier", 409), /You can't do that now/],
    [apiError("not_found", 404), /belongs to another shop/],
    [new Error("offline"), /Check your internet/],
  ])("explains %s in plain words and stays usable", async (error, text) => {
    request.mockRejectedValue(error);
    const onDelivered = vi.fn();
    wrap(
      <DeliveryPinEntry
        orderId={ORDER_ID}
        state="open"
        onDelivered={onDelivered}
        onStale={vi.fn()}
      />,
    );
    enter("1234");
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByText(/server text/)).toBeNull();
    expect(screen.getByTestId("vendor-delivery-pin-submit")).toBeEnabled();
    expect(onDelivered).not.toHaveBeenCalled();
  });

  it("stops asking once Convergeo has to settle the order", async () => {
    request.mockRejectedValue(apiError("delivery_pin_admin_review", 409));
    wrap(
      <DeliveryPinEntry orderId={ORDER_ID} state="open" onDelivered={vi.fn()} onStale={vi.fn()} />,
    );
    enter("1234");
    expect(await screen.findByTestId("vendor-delivery-pin-review")).toBeInTheDocument();
    expect(screen.queryByTestId("vendor-delivery-pin-input")).toBeNull();
  });
});

describe("order page", () => {
  const order = (status: string, pinState?: DeliveryPinState) => ({
    id: ORDER_ID,
    status,
    fulfilment: "delivery",
    cod: false,
    paid: true,
    delivery_fee_ngwee: 0,
    created_at: "2026-07-10T10:00:00Z",
    customer_id: "c",
    items: [],
    timeline: [],
    available_actions: [],
    ...(pinState ? { delivery_pin_state: pinState } : {}),
  });

  it.each([undefined, "none"] as const)("is unchanged when the state is %s", async (state) => {
    request.mockImplementation(async (path: string) =>
      path.endsWith("/delivery") ? { enabled: false, dispatch: null } : order("shipped", state),
    );
    wrap(<OrderDetailView orderId={ORDER_ID} />);
    expect(await screen.findByTestId("vendor-order-next-step")).toBeInTheDocument();
    expect(screen.queryByTestId("vendor-delivery-pin")).toBeNull();
  });

  it("replaces 'nothing to do now' with the PIN entry, then shows the order as delivered", async () => {
    let delivered = false;
    request.mockImplementation(async (path: string) => {
      if (path.endsWith("/delivery")) return { enabled: false, dispatch: null };
      if (path.endsWith("/delivered")) {
        delivered = true;
        return { order_id: ORDER_ID, status: "delivered" };
      }
      return delivered ? order("delivered", "none") : order("shipped", "open");
    });
    wrap(<OrderDetailView orderId={ORDER_ID} />);
    expect(await screen.findByTestId("vendor-delivery-pin")).toBeInTheDocument();
    expect(screen.queryByTestId("vendor-order-next-step")).toBeNull();
    enter("4821");
    expect(await screen.findByText("Delivered. The PIN matched.")).toBeInTheDocument();
    expect(screen.getByTestId("vendor-order-status")).toHaveAttribute("data-status", "delivered");
    expect(screen.queryByTestId("vendor-delivery-pin")).toBeNull();
  });

  it("catches up when an earlier try did arrive but its answer was lost", async () => {
    let tries = 0;
    request.mockImplementation(async (path: string) => {
      if (path.endsWith("/delivery")) return { enabled: false, dispatch: null };
      if (path.endsWith("/delivered")) {
        tries += 1;
        throw tries === 1 ? new Error("offline") : apiError("order_invalid_transition", 409);
      }
      return tries > 0 ? order("delivered", "none") : order("shipped", "open");
    });
    wrap(<OrderDetailView orderId={ORDER_ID} />);
    await screen.findByTestId("vendor-delivery-pin");
    enter("4821");
    expect(await screen.findByText(/Check your internet/)).toBeInTheDocument();
    enter("4821");
    await waitFor(() => expect(screen.queryByTestId("vendor-delivery-pin")).toBeNull());
    expect(screen.getByTestId("vendor-order-status")).toHaveAttribute("data-status", "delivered");
  });
});
