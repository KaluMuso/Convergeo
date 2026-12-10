import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";

import vendorMessages from "../../../../../../packages/i18n/messages/en/vendor.json";

import { PayoutsView } from "./payouts-view";

import type { PayoutBalances } from "../_lib/payouts-client";

const { getBalances, getHistory, downloadOrdersPayoutsCsv } = vi.hoisted(() => ({
  getBalances: vi.fn(),
  getHistory: vi.fn(),
  downloadOrdersPayoutsCsv: vi.fn(),
}));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: { access_token: "test-token", user: { id: "vendor-1" } },
    loading: false,
  }),
}));
vi.mock("../_lib/payouts-client", () => ({
  createPayoutsClient: () => ({ getBalances, getHistory, downloadOrdersPayoutsCsv }),
}));

const copy = vendorMessages.payouts;

function balances(patch: Partial<PayoutBalances>): PayoutBalances {
  return {
    escrow_held_ngwee: 0,
    released_available_ngwee: 45_000,
    paid_out_ngwee: 0,
    payouts_blocked: false,
    payouts_paused: false,
    payout_hold_until: null,
    payout_msisdn: null,
    payout_rail: null,
    ...patch,
  };
}

function renderView() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor: { payouts: copy } }}>
      <PayoutsView locale="en" />
    </NextIntlClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

it("tells the vendor plainly when payouts are switched off", async () => {
  getBalances.mockResolvedValue(balances({ payouts_paused: true }));
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  const notice = await screen.findByTestId("payouts-paused-notice");
  expect(notice).toHaveTextContent(copy.paused.noticeTitle);
  expect(notice).toHaveTextContent(copy.paused.noticeBody);
  // The available balance stays visible next to the notice — honest, not hidden.
  expect(screen.getByText(copy.balances.released)).toBeInTheDocument();
});

it("shows no pause notice once payouts are running", async () => {
  getBalances.mockResolvedValue(balances({ payouts_paused: false }));
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  expect(await screen.findByText(copy.balances.released)).toBeInTheDocument();
  expect(screen.queryByTestId("payouts-paused-notice")).not.toBeInTheDocument();
});

it("shows payout date above the reference in history", async () => {
  getBalances.mockResolvedValue(balances({}));
  getHistory.mockResolvedValue({
    items: [
      {
        id: "p1",
        amount_ngwee: 12_000,
        rail: "mtn",
        status: "paid",
        lenco_reference: "pay-test-ref",
        created_at: "2026-11-20T10:00:00.000Z",
      },
    ],
  });

  renderView();

  expect(await screen.findByText("pay-test-ref")).toBeInTheDocument();
  expect(screen.getByText(/Nov/i)).toBeInTheDocument();
});

it("keeps the 24-hour method-change hold separate from the platform pause", async () => {
  getBalances.mockResolvedValue(
    balances({
      payouts_blocked: true,
      payout_hold_until: "2026-12-07T06:51:00.000Z",
    }),
  );
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  expect(await screen.findByText(copy.hold.noticeTitle)).toBeInTheDocument();
  expect(screen.queryByTestId("payouts-paused-notice")).not.toBeInTheDocument();
});

it("shows the hold end time in Lusaka on the 24-hour banner", async () => {
  getBalances.mockResolvedValue(
    balances({
      payouts_blocked: true,
      payout_hold_until: "2026-12-07T06:51:00.000Z",
    }),
  );
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  const body = await screen.findByTestId("payout-hold-notice-body");
  expect(body).toHaveTextContent("Mon, 7 Dec, 08:51");
  expect(body.textContent).toContain("until");
});

it("shows earned, held and paid amounts plus history while payouts are off (K17.26 owed)", async () => {
  getBalances.mockResolvedValue(
    balances({
      payouts_paused: true,
      released_available_ngwee: 1_726,
      escrow_held_ngwee: 500,
      paid_out_ngwee: 200,
    }),
  );
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  expect(await screen.findByTestId("payouts-paused-notice")).toBeInTheDocument();
  expect(screen.queryByTestId("vendor-payouts-pilot")).not.toBeInTheDocument();
  expect(screen.getByTestId("payouts-earned")).toHaveTextContent("K24.26");
  expect(screen.getByText(copy.balances.escrowHeld).parentElement).toHaveTextContent("K5.00");
  expect(screen.getByText(copy.balances.released).parentElement).toHaveTextContent("K17.26");
  expect(screen.getByText(copy.balances.paidOut).parentElement).toHaveTextContent("K2.00");
  expect(screen.queryByText(/no balance/i)).not.toBeInTheDocument();
});

it("shows the orders and payouts CSV export with a date range", async () => {
  getBalances.mockResolvedValue(balances({}));
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  const section = await screen.findByTestId("payouts-orders-export");
  expect(section).toHaveTextContent(copy.exportOrdersPayouts.heading);
  expect(
    screen.getByRole("button", { name: copy.exportOrdersPayouts.downloadCsv }),
  ).toBeInTheDocument();
});

it("keeps total earned steady while a payout is in flight (reserved counts toward earned)", async () => {
  getBalances.mockResolvedValue(
    balances({
      payouts_paused: false,
      released_available_ngwee: 776,
      reserved_ngwee: 950,
      escrow_held_ngwee: 0,
      paid_out_ngwee: 0,
    }),
  );
  getHistory.mockResolvedValue({ items: [] });

  renderView();

  expect(await screen.findByTestId("payouts-earned")).toHaveTextContent("K17.26");
});
