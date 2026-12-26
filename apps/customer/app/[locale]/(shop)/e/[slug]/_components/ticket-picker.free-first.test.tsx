// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import enEvents from "../../../../../../../../packages/i18n/messages/en/events.json";

import { TicketPicker, type TicketPickerType } from "./ticket-picker";

vi.mock("@vergeo/auth", () => ({
  createBrowserClient: () => ({
    auth: { getSession: async () => ({ data: { session: null } }) },
  }),
}));

const copy = enEvents.ticketPurchase;

function ticket(id: string, priceNgwee: number): TicketPickerType {
  return {
    id,
    kind: priceNgwee ? "tier" : "free_rsvp",
    name: id,
    price_ngwee: priceNgwee,
    qty_cap: null,
    tickets_sold: 0,
    is_sold_out: false,
    is_free: priceNgwee === 0,
    attendee_named: false,
    early_bird_price_ngwee: null,
    early_bird_until: null,
    tiers: [],
  };
}

async function show(ticketTypes: TicketPickerType[], paidTicketsLive: boolean) {
  render(
    <NextIntlClientProvider locale="en" messages={{ events: enEvents }}>
      <TicketPicker
        eventSlug="jazz-night"
        instances={[
          {
            id: "date",
            starts_at: "2099-06-01T10:00:00Z",
            ends_at: "2099-06-01T12:00:00Z",
            capacity: 20,
            spots_sold: 0,
            spots_remaining: 20,
            is_sold_out: false,
          },
        ]}
        ticketTypes={ticketTypes}
        isSoldOut={false}
        paidTicketsLive={paidTicketsLive}
      />
    </NextIntlClientProvider>,
  );
  await act(async () => {});
}

afterEach(cleanup);

describe("free tickets before paid ones", () => {
  it("offers the free ticket and marks the paid one as coming soon", async () => {
    await show([ticket("VIP", 20000), ticket("Entry", 0)], false);

    expect(screen.getByRole("combobox", { name: copy.selectType })).toHaveValue("Entry");
    expect(screen.getByRole("option", { name: /VIP.*coming soon/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: copy.freeRsvpCta })).toBeEnabled();
    expect(screen.getByTestId("paid-tickets-coming-soon")).toBeInTheDocument();
  });

  it("offers no way to pay when every ticket is paid", async () => {
    await show([ticket("VIP", 20000)], false);

    expect(screen.getByTestId("paid-tickets-coming-soon")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByLabelText(copy.promoCode)).not.toBeInTheDocument();
  });

  it("sells paid tickets once they are open", async () => {
    await show([ticket("VIP", 20000), ticket("Entry", 0)], true);

    expect(screen.queryByTestId("paid-tickets-coming-soon")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: copy.payCta })).toBeEnabled();
    expect(screen.getByTestId("ticket-add-to-cart")).toBeEnabled();
  });

  it("brings the guest back to this event after signing in", async () => {
    await show([ticket("Entry", 0)], false);

    expect(screen.getByRole("link", { name: copy.loginRequired })).toHaveAttribute(
      "href",
      "/en/login?next=%2Fen%2Fe%2Fjazz-night",
    );
  });
});
