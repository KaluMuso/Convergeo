// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import vendorMessages from "../../../../../../../packages/i18n/messages/en/vendor.json";

import { PayoutPromise } from "./payout-promise";

type PayoutMessages = Record<string, string>;
const payout = (vendorMessages as { pitch: { payout: PayoutMessages } }).pitch.payout;

// Real en copy, keyed like the pitch translator (`payout.<key>`).
const t = (key: string): string => payout[key.replace(/^payout\./, "")] ?? key;

afterEach(cleanup);

describe("vendor pitch payout promise (pay_at_door)", () => {
  it("shows the cash-on-delivery claim when the flag is ON", () => {
    render(<PayoutPromise t={t} payAtDoor />);
    expect(screen.getByText(/cash on delivery/i)).toBeInTheDocument();
  });

  it("hides the cash claim when the flag is OFF", () => {
    render(<PayoutPromise t={t} payAtDoor={false} />);
    expect(screen.queryByText(/cash/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Mobile Money or card/i)).toBeInTheDocument();
  });

  it("fails closed when the flag reading is missing", () => {
    render(<PayoutPromise t={t} />);
    expect(screen.queryByText(/cash/i)).not.toBeInTheDocument();
  });
});
