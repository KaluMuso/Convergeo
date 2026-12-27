import { describe, expect, it } from "vitest";

import {
  computePayWithinParts,
  filterAwaitingGroups,
  formatPayWithinLabel,
  groupPayBy,
  isPayByExpired,
} from "./to-pay-utils";

import type { CheckoutGroup } from "./orders-api";

const sampleGroup = (overrides: Partial<CheckoutGroup> = {}): CheckoutGroup => ({
  checkout_group_id: "grp-1",
  created_at: "2026-12-07T10:00:00Z",
  total_ngwee: 5000,
  awaiting_payment_count: 1,
  awaiting_payment_total_ngwee: 5000,
  pay_by: "2026-12-07T12:00:00Z",
  orders: [
    {
      id: "ord-1",
      vendor_id: "v1",
      vendor_name: "Shop A",
      status: "placed",
      fulfilment: "delivery",
      cod: false,
      paid: false,
      payment_mode: "prepaid",
      total_ngwee: 5000,
      item_count: 1,
      created_at: "2026-12-07T10:00:00Z",
      awaiting_payment: true,
      pay_by: "2026-12-07T12:00:00Z",
    },
  ],
  ...overrides,
});

describe("to-pay-utils", () => {
  it("filters checkout groups that still await payment", () => {
    const groups = [
      sampleGroup(),
      sampleGroup({
        checkout_group_id: "grp-2",
        awaiting_payment_count: 0,
        orders: [
          {
            ...sampleGroup().orders[0]!,
            id: "ord-2",
            awaiting_payment: false,
          },
        ],
      }),
    ];
    expect(filterAwaitingGroups(groups).map((g) => g.checkout_group_id)).toEqual(["grp-1"]);
  });

  it("picks the earliest pay_by deadline on a group", () => {
    const group = sampleGroup({
      pay_by: null,
      orders: [
        { ...sampleGroup().orders[0]!, pay_by: "2026-12-07T14:00:00Z" },
        {
          ...sampleGroup().orders[0]!,
          id: "ord-2",
          pay_by: "2026-12-07T11:00:00Z",
        },
      ],
    });
    expect(groupPayBy(group)).toBe("2026-12-07T11:00:00Z");
  });

  it("marks pay_by in the past as expired", () => {
    expect(isPayByExpired("2020-01-01T00:00:00Z", Date.parse("2026-01-01T00:00:00Z"))).toBe(true);
    expect(isPayByExpired("2099-01-01T00:00:00Z", Date.parse("2026-01-01T00:00:00Z"))).toBe(false);
  });

  it("formats pay-within labels for hours, minutes, and expiry", () => {
    const templates = {
      withinMinutes: "Pay within {minutes}m",
      withinHoursOnly: "Pay within {hours}h",
      withinHoursMinutes: "Pay within {hours}h {minutes}m",
      withinDaysHoursMinutes: "Pay within {days}d {hours}h {minutes}m",
      expired: "Expired",
    };
    const now = Date.parse("2026-12-10T10:00:00Z");
    expect(
      formatPayWithinLabel(computePayWithinParts("2026-12-10T11:48:00Z", now), templates),
    ).toBe("Pay within 1h 48m");
    expect(
      formatPayWithinLabel(computePayWithinParts("2026-12-10T10:12:00Z", now), templates),
    ).toBe("Pay within 12m");
    expect(
      formatPayWithinLabel(computePayWithinParts("2026-12-10T09:00:00Z", now), templates),
    ).toBe("Expired");
  });
});
