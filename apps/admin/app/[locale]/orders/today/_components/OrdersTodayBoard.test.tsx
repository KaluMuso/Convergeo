// No @testing-library in this app: render the initial (loading) state to a static
// string, as the other admin component tests do.
import { NextIntlClientProvider } from "next-intl";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { OrdersTodayBoard } from "./OrdersTodayBoard";

const messages = {
  admin: {
    boards: {
      views: {
        ordersToday: {
          title: "Today's orders",
          subtitle: "Read-only",
          dayLabel: "Lusaka day {day}",
          statusHeading: "By status",
          listHeading: "Newest first",
          empty: "No orders yet today.",
          loading: "Loading…",
          retry: "Retry",
          permissionDenied: "Denied",
          error: "Error",
          openOrder: "Open",
          statuses: { placed: "Placed", confirmed: "Confirmed" },
        },
      },
    },
  },
};

vi.mock("../../_components/api", () => ({
  ordersApi: {
    request: vi.fn(async () => ({
      day: "2026-12-20",
      by_status: {
        placed: 1,
        confirmed: 0,
        processing: 0,
        ready: 0,
        shipped: 0,
        delivered: 0,
        completed: 0,
        cancelled: 0,
      },
      orders: [
        {
          id: "00000000-0000-0000-0000-0000000000a1",
          status: "placed",
          total_ngwee: 12_500,
          vendor_display_name: "Test Shop",
          created_at: "2026-12-20T08:00:00Z",
        },
      ],
    })),
  },
}));

describe("OrdersTodayBoard", () => {
  it("renders the loading state first", () => {
    const html = renderToStaticMarkup(
      <NextIntlClientProvider locale="en" messages={messages}>
        <OrdersTodayBoard locale="en" />
      </NextIntlClientProvider>,
    );
    expect(html).toContain('data-testid="orders-today-loading"');
    expect(html).toContain("Loading…");
  });
});
