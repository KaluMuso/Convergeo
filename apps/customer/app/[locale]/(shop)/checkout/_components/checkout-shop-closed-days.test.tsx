// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import checkoutMessages from "../../../../../../../packages/i18n/messages/en/checkout.json";

import { StepFulfilment } from "./step-fulfilment-step";
import { StepReview } from "./step-review";

import type { CheckoutSession, FulfilmentStepLabels } from "./step-fulfilment";
import type { PaymentOptions } from "./step-payment";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
}));

const catalogue = checkoutMessages.checkout.fulfilment;
const guide = {
  ...catalogue.guide,
  promiseTodayTemplate: catalogue.guide.promiseToday,
  promiseTomorrowTemplate: catalogue.guide.promiseTomorrow,
  promiseLaterTemplate: catalogue.guide.promiseLater,
};
const labels = {
  ...catalogue,
  guide,
  area: undefined,
  loading: checkoutMessages.checkout.loading,
  error: checkoutMessages.checkout.error,
  zoneFee: (amount: string) => catalogue.zoneFee.replace("{amount}", amount),
  zoneLabel: (zone: string) => catalogue.zoneLabel.replace("{zone}", zone),
  pickupAt: (landmark: string) => catalogue.pickupAt.replace("{landmark}", landmark),
  pickupHours: (hours: string) => catalogue.pickupHours.replace("{hours}", hours),
  pilotOrderLimitTemplate: checkoutMessages.checkout.payment.pilotOrderLimit,
} as unknown as FulfilmentStepLabels;

const countdownLabels = {
  ...checkoutMessages.checkout.countdown,
  ariaLive: (time: string) => checkoutMessages.checkout.countdown.ariaLive.replace("{time}", time),
};

function buildSession(
  openDays: string[] | null | undefined,
  item: Record<string, unknown> = {},
): CheckoutSession {
  return {
    session_id: "sess-1",
    expires_at: "2030-01-01T00:00:00Z",
    reservation_ttl_min: 15,
    subtotal_ngwee: 98_000,
    contact_skipped: false,
    vendor_groups: [
      {
        vendor_id: "v1",
        vendor_name: "Shop",
        items: [
          {
            id: "line-1",
            listing_id: "listing-1",
            vendor_id: "v1",
            qty: 1,
            unit_price_ngwee: 98_000,
            line_total_ngwee: 98_000,
            title_override: "Item",
            ...item,
          },
        ],
        subtotal_ngwee: 98_000,
        delivery_eligible: true,
        pickup_location: null,
        open_days: openDays,
      },
    ],
  } as CheckoutSession;
}

function renderFulfilment(session: CheckoutSession) {
  return render(
    <StepFulfilment
      locale="en"
      session={session}
      accessToken="token"
      labels={labels}
      countdownLabels={countdownLabels}
      reservationExpiredMessage={checkoutMessages.checkout.reservationExpired}
      cartPath="/en/cart"
      pilotMaxOrderNgwee={null}
    />,
  );
}

// Wednesday 11 Nov 2026, 09:00 in Lusaka.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-11T07:00:00Z"));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("checkout respects the days a shop is closed", () => {
  it("promises the next working day, never today, when the shop is open or its hours are unknown", () => {
    renderFulfilment(buildSession(["mon", "tue", "wed", "thu", "fri", "sat"]));
    expect(screen.getByTestId("checkout-dispatch-cutoff")).toHaveTextContent(guide.cutoffBefore);
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");
    expect(screen.getByTestId("checkout-promise")).not.toHaveTextContent("Delivery today");
    cleanup();
    renderFulfilment(buildSession(null));
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");
    expect(screen.getByTestId("checkout-promise")).not.toHaveTextContent("Delivery today");
  });

  it("after 14:00 the card names one arrival day and never a later one", () => {
    vi.setSystemTime(new Date("2026-11-11T13:00:00Z")); // Wed 15:00 in Lusaka
    renderFulfilment(buildSession(["mon", "tue", "wed", "thu", "fri", "sat"]));
    const card = screen.getByTestId("checkout-dispatch-cutoff");
    expect(card).toHaveTextContent(guide.cutoffBefore);
    expect(card).not.toHaveTextContent("leaves the shop");
    expect(card).not.toHaveTextContent("after that");
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");
  });

  it("a shop closed tomorrow: the card does not promise a day earlier than the promise line", () => {
    // Tue 10 Nov 2026, 09:00 Lusaka; the shop is closed on Wednesdays.
    vi.setSystemTime(new Date("2026-11-10T07:00:00Z"));
    renderFulfilment(buildSession(["mon", "tue", "thu", "fri", "sat"]));
    const card = screen.getByTestId("checkout-dispatch-cutoff");
    expect(card).toHaveTextContent("the shop is open");
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Thursday");
  });

  it("made-to-order carts promise no arrival day; the item's own making time applies", () => {
    renderFulfilment(
      buildSession(["mon", "tue", "wed", "thu", "fri", "sat"], {
        fulfilment_mode: "made_to_order",
        lead_time_days: 5,
      }),
    );
    const card = screen.getByTestId("checkout-dispatch-cutoff");
    expect(card).toHaveTextContent(guide.cutoffMadeToOrder);
    expect(card).not.toHaveTextContent("next working day");
    expect(screen.queryByTestId("checkout-promise")).toBeNull();
  });

  it("never says today when the shop is closed on Wednesdays", () => {
    renderFulfilment(buildSession(["mon", "tue", "thu", "fri", "sat"]));
    expect(screen.getByTestId("checkout-dispatch-cutoff")).not.toHaveTextContent("today");
    expect(screen.getByTestId("checkout-promise")).toHaveTextContent("Delivery tomorrow");
  });

  it("a Sunday only shop promises no day: the shop confirms it", () => {
    renderFulfilment(buildSession(["sun"]));
    const card = screen.getByTestId("checkout-dispatch-cutoff");
    expect(card).toHaveTextContent(guide.shopConfirmsDay);
    expect(card).not.toHaveTextContent(guide.cutoffBefore);
    expect(screen.queryByTestId("checkout-promise")).toBeNull();
  });

  it("shops in one cart that share no open day promise no day", () => {
    const session = buildSession(["mon", "tue"]);
    const first = session.vendor_groups[0]!;
    session.vendor_groups.push({
      ...first,
      vendor_id: "v2",
      vendor_name: "Other shop",
      open_days: ["fri"],
      items: first.items.map((item) => ({ ...item, id: "line-2", vendor_id: "v2" })),
    });
    renderFulfilment(session);
    expect(screen.getByTestId("checkout-dispatch-cutoff")).toHaveTextContent(guide.shopConfirmsDay);
    expect(screen.queryByTestId("checkout-promise")).toBeNull();
  });

  it("review shows no ready date for a Sunday only shop", () => {
    renderReview(buildSession(["sun"], { fulfilment_mode: "made_to_order", lead_time_days: 2 }));
    expect(screen.getByText("The shop will confirm the day.")).toBeInTheDocument();
    expect(screen.queryByText(/Ready /)).toBeNull();
  });

  const mto = { fulfilment_mode: "made_to_order", lead_time_days: 2 };

  it("review shows no delivery date when the shops share no open day", () => {
    renderReview(buildSession(["mon", "tue"], mto), { deliveryOpenDays: [] }, "delivery");
    expect(screen.getByText("The shop will confirm the day.")).toBeInTheDocument();
    expect(screen.queryByText(/Arrives /)).toBeNull();
  });

  it("review shows no delivery date when the fulfilment step found none to promise", () => {
    renderReview(buildSession(null, mto), { promiseNeedsShop: true }, "delivery");
    expect(screen.getByText("The shop will confirm the day.")).toBeInTheDocument();
    expect(screen.queryByText(/Arrives /)).toBeNull();
  });

  it("review shows no delivery date for a Saturday only shop and a Work address", () => {
    renderReview(buildSession(["sat"], mto), { addressType: "work" }, "delivery");
    expect(screen.getByText("The shop will confirm the day.")).toBeInTheDocument();
    renderReview(buildSession(["sat"], mto), { addressType: "home" }, "delivery");
    expect(screen.getByText(/Arrives Sat/)).toBeInTheDocument();
  });

  it("review never delivers to a Work address on a Saturday", () => {
    // Wed 11 Nov + 2 days of lead + 1 day to deliver is Saturday 14 Nov for a Home address.
    renderReview(buildSession(null, mto), { addressType: "home" }, "delivery");
    expect(screen.getByText(/Arrives Sat/)).toBeInTheDocument();
    cleanup();
    renderReview(buildSession(null, mto), { addressType: "work" }, "delivery");
    expect(screen.getByText(/Arrives Mon/)).toBeInTheDocument();
  });

  it("review never shows a made-to-order ready date on a day the shop is closed", () => {
    renderReview(
      buildSession(["mon", "tue", "wed", "thu"], {
        fulfilment_mode: "made_to_order",
        lead_time_days: 2,
      }),
    );
    // Wed + 2 days is Friday 13 Nov, but the shop is shut Friday to Sunday: Monday 16 Nov.
    expect(screen.getByText(/Ready Mon/)).toBeInTheDocument();
  });
});

function renderReview(
  session: CheckoutSession,
  fulfilmentExtra: Partial<React.ComponentProps<typeof StepReview>["fulfilment"] & object> = {},
  kind: "pickup" | "delivery" = "pickup",
) {
  const totals: PaymentOptions = {
    session_id: "sess-1",
    subtotal_ngwee: 98_000,
    delivery_fee_ngwee: 0,
    total_ngwee: 98_000,
    cod_cap_ngwee: 50_000,
    cod_eligible: false,
  };
  const reviewLabels = {
    ...checkoutMessages.checkout.review,
    qtyTemplate: checkoutMessages.checkout.review.qty,
    estimatedReady: "Ready {date}",
    estimatedDelivery: "Arrives {date}",
    saleUnits: checkoutMessages.cart.saleUnits,
    madeToOrderLeadTime: checkoutMessages.cart.madeToOrderLeadTime,
  } as unknown as React.ComponentProps<typeof StepReview>["labels"];
  return render(
    <NextIntlClientProvider
      locale="en"
      messages={{
        checkout: { cart: checkoutMessages.cart, ...checkoutMessages.checkout },
      }}
    >
      <StepReview
        locale="en"
        session={session}
        totals={totals}
        payment={{ method: "momo", rail: "mtn", payer_number: "+260971000001" }}
        labels={reviewLabels}
        fulfilment={{
          groups: [
            {
              vendor_id: "v1",
              fulfilment: kind,
            } as never,
          ],
          landmark: null,
          ...fulfilmentExtra,
        }}
        pilotMaxOrderNgwee={null}
        onPlaceOrder={vi.fn()}
      />
    </NextIntlClientProvider>,
  );
}
