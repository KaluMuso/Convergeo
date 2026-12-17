import { describe, expect, it } from "vitest";

import { needsCashBooking } from "./cash-collection";

import type { OrderDetail } from "./api";

function order(over: Partial<OrderDetail>): OrderDetail {
  return {
    id: "o1",
    status: "delivered",
    cod: true,
    ledger: [],
    ...over,
  } as OrderDetail;
}

const txn = (kind: string) => ({ id: "t", kind, created_at: "", postings: [] });

describe("needsCashBooking", () => {
  it("is true for a delivered cash order with no cash entry", () => {
    expect(needsCashBooking(order({}))).toBe(true);
    expect(needsCashBooking(order({ status: "completed" }))).toBe(true);
  });

  it("is false once the cash is booked, whoever collected it", () => {
    for (const kind of ["cod_collected", "cod_collected_by_vendor", "door_payment_collected"]) {
      expect(needsCashBooking(order({ ledger: [txn(kind)] }))).toBe(false);
    }
  });

  it("stays true when only unrelated ledger rows exist", () => {
    expect(needsCashBooking(order({ ledger: [txn("commission_capture")] }))).toBe(true);
  });

  it("is false for prepaid orders and for orders not yet delivered", () => {
    expect(needsCashBooking(order({ cod: false }))).toBe(false);
    for (const status of ["placed", "confirmed", "shipped", "cancelled", "refunded"]) {
      expect(needsCashBooking(order({ status }))).toBe(false);
    }
  });
});
