// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import {
  DispatchCutoffBanner,
  OrderNextStepCard,
  OrderPaymentExplainer,
  OrderStatusTimeline,
} from "./order-guidance";

afterEach(() => {
  cleanup();
});

function wrap(node: React.ReactNode) {
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{ vendor: vendorMessages }}
      timeZone="Africa/Lusaka"
    >
      {node}
    </NextIntlClientProvider>,
  );
}

describe("order guidance", () => {
  it("tells the vendor what to do now on a new delivery order, with the cut-off", () => {
    wrap(
      <OrderNextStepCard
        locale="en"
        order={{ status: "placed", fulfilment: "delivery", cod: true, paid: false }}
      />,
    );
    const card = screen.getByTestId("vendor-order-next-step");
    expect(within(card).getByText("What to do now")).toBeInTheDocument();
    expect(within(card).getByText("Accept or reject this order")).toBeInTheDocument();
    expect(within(card).getByTestId("vendor-dispatch-cutoff")).toBeInTheDocument();
  });

  it("does not promise a handover code on a shipped delivery while courier dispatch is off", () => {
    wrap(
      <OrderNextStepCard
        locale="en"
        order={{ status: "shipped", fulfilment: "delivery", cod: true, paid: false }}
      />,
    );
    const card = screen.getByTestId("vendor-order-next-step");
    expect(within(card).getByText(/we confirm the delivery with the customer/)).toBeInTheDocument();
    expect(card.textContent ?? "").not.toMatch(/code/i);
  });

  it("mentions the handover code only when courier dispatch is on", () => {
    wrap(
      <OrderNextStepCard
        locale="en"
        courierDispatchEnabled
        order={{ status: "shipped", fulfilment: "delivery", cod: true, paid: false }}
      />,
    );
    expect(screen.getByText(/gives the rider a code to confirm delivery/)).toBeInTheDocument();
  });

  it("links pickup handover to the Scan page", () => {
    wrap(
      <OrderNextStepCard
        locale="en"
        order={{ status: "ready", fulfilment: "pickup", cod: false, paid: true }}
      />,
    );
    expect(screen.getByText("What happens next")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open Scan to hand over" })).toHaveAttribute(
      "href",
      "/en/scan",
    );
    expect(screen.queryByTestId("vendor-dispatch-cutoff")).not.toBeInTheDocument();
  });

  it("explains COD: the customer pays the rider and Convergeo settles", () => {
    wrap(<OrderPaymentExplainer cod paid={false} />);
    expect(screen.getByText(/pays the rider in cash/)).toBeInTheDocument();
    expect(screen.getByText(/Convergeo settles the order money with you/)).toBeInTheDocument();
    // Already sent, or collected at the counter: there is nothing left to confirm by phone.
    expect(screen.queryByTestId("vendor-order-cod-call-first")).not.toBeInTheDocument();
  });

  it("says the shop keeps the cash when it delivers or hands over the order itself", () => {
    wrap(<OrderPaymentExplainer cod paid={false} shopCollects />);
    expect(screen.getByText(/You keep that cash/)).toBeInTheDocument();
    expect(screen.getByText(/come off your balance/)).toBeInTheDocument();
    expect(screen.queryByText(/pays the rider/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Convergeo settles/)).not.toBeInTheDocument();
  });

  it("tells the shop not to send until the phone is confirmed", () => {
    wrap(<OrderPaymentExplainer cod paid={false} awaitingSend phoneConfirmPending />);
    expect(screen.getByTestId("vendor-order-cod-call-first")).toHaveTextContent(
      /Don't send this order yet/,
    );
  });

  it("says the order can be sent once the phone is confirmed", () => {
    wrap(<OrderPaymentExplainer cod paid={false} awaitingSend />);
    expect(screen.getByTestId("vendor-order-cod-call-first")).toHaveTextContent(
      /phone is confirmed/,
    );
  });

  it("shows the customer's number on cash orders only when one is given", () => {
    wrap(<OrderPaymentExplainer cod paid={false} customerPhone="+260971234567" />);
    expect(screen.getByTestId("vendor-order-cod-customer-phone")).toHaveAttribute(
      "href",
      "tel:+260971234567",
    );
  });

  it("never shows a phone on a prepaid order", () => {
    wrap(<OrderPaymentExplainer cod={false} paid customerPhone="+260971234567" />);
    expect(screen.queryByTestId("vendor-order-cod-customer-phone")).not.toBeInTheDocument();
  });

  it("renders the full lifecycle with the current step marked", () => {
    wrap(
      <OrderStatusTimeline
        order={{
          status: "processing",
          fulfilment: "delivery",
          timeline: [{ to_status: "placed", note: null, created_at: "2026-11-13T07:00:00Z" }],
        }}
        statusLabel={(status) => status}
      />,
    );
    const items = within(screen.getByTestId("vendor-order-timeline")).getAllByRole("listitem");
    expect(items).toHaveLength(6);
    expect(items[2]).toHaveAttribute("aria-current", "step");
    expect(items[2]).toHaveAttribute("data-step-status", "processing");
    expect(items[5]).toHaveAttribute("data-step-state", "upcoming");
  });
  it("a delivery order marked ready for the rider waits for the rider, not a buyer", () => {
    wrap(
      <OrderNextStepCard
        locale="en"
        order={{ status: "ready", fulfilment: "delivery", cod: true, paid: false }}
      />,
    );
    const card = screen.getByTestId("vendor-order-next-step");
    expect(card).toHaveAttribute("data-step", "awaitRider");
    expect(within(card).getByText("Hand the parcel to the rider")).toBeInTheDocument();
    expect(card.textContent ?? "").not.toMatch(/customer|QR|PIN|pickup|scan/i);
    expect(within(card).queryByRole("link")).not.toBeInTheDocument();
  });

  it("shows the ready step and marks earlier steps done on a ready delivery order", () => {
    wrap(
      <OrderStatusTimeline
        order={{
          status: "ready",
          fulfilment: "delivery",
          timeline: [{ to_status: "ready", note: null, created_at: "2026-11-13T09:00:00Z" }],
        }}
        statusLabel={(status) => status}
      />,
    );
    const items = within(screen.getByTestId("vendor-order-timeline")).getAllByRole("listitem");
    expect(items).toHaveLength(7);
    // `placed` has no timeline event but is behind the current step, so it is done.
    expect(items[0]).toHaveAttribute("data-step-state", "done");
    expect(items[3]).toHaveAttribute("data-step-status", "ready");
    expect(items[3]).toHaveAttribute("aria-current", "step");
    expect(items[4]).toHaveAttribute("data-step-state", "upcoming");
  });

  it("every vendor action has a help line and a fulfilment-aware ready label", () => {
    const orders = vendorMessages.orders;
    for (const action of [
      "confirm",
      "reject",
      "pack",
      "ship",
      "ready_for_pickup",
      "ready_for_collection",
    ]) {
      expect(orders.actions.after).toHaveProperty(action);
    }
    expect(orders.status.readyForRider).toBeTruthy();
    expect(orders.success.readyForRider).toBeTruthy();
  });
});

describe("dispatch cut-off banner on a closed day", () => {
  it("says nothing goes out today instead of counting down", () => {
    wrap(<DispatchCutoffBanner cutoff={{ phase: "closed" }} />);
    const banner = screen.getByTestId("vendor-dispatch-cutoff");
    expect(banner).toHaveAttribute("data-phase", "closed");
    expect(within(banner).getByText("No deliveries go out today")).toBeInTheDocument();
    expect(banner.textContent ?? "").not.toMatch(/14:00|left/);
  });
});
