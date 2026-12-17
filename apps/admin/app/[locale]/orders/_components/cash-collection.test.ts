import { describe, expect, it } from "vitest";

import {
  canOfferCashBooking,
  cashAmountNgwee,
  deliveryDispatch,
  needsCashBooking,
  needsCashFinish,
} from "./cash-collection";

import type { OrderDetail } from "./api";
import type { Board, Dispatch } from "./dispatch-board-model";

function order(over: Partial<OrderDetail>): OrderDetail {
  return {
    id: "o1",
    status: "delivered",
    cod: true,
    ledger: [],
    items: [{ unit_price_ngwee: 20_000, qty: 2 }],
    delivery_fee_ngwee: 5_000,
    ...over,
  } as unknown as OrderDetail;
}

const txn = (kind: string) => ({ id: "t", kind, created_at: "", postings: [] });

function dispatch(over: Partial<Dispatch>): Dispatch {
  return {
    id: "d1",
    order_id: "o1",
    status: "delivered",
    direction: "delivery",
    cod_amount_ngwee: 45_000,
    door_payment_state: null,
    ...over,
  } as unknown as Dispatch;
}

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

  it("is hidden while a mobile-money door payment is unsettled or settled", () => {
    for (const state of ["arrived", "pending", "paid", "exception"] as const) {
      expect(needsCashBooking(order({}), dispatch({ door_payment_state: state }))).toBe(false);
    }
  });

  it("is shown when the door payment was cash or failed or never started", () => {
    for (const state of [null, "cash", "failed"] as const) {
      expect(needsCashBooking(order({}), dispatch({ door_payment_state: state }))).toBe(true);
    }
  });
});

describe("deliveryDispatch and cashAmountNgwee", () => {
  const board = (dispatches: Dispatch[]) => ({ dispatches }) as unknown as Board;

  it("ignores a return-trip dispatch, which never carries cash", () => {
    const ret = dispatch({
      id: "r1",
      direction: "return",
      cod_amount_ngwee: 0,
    });
    expect(deliveryDispatch(order({}), board([ret]))).toBeNull();
    const out = dispatch({});
    expect(deliveryDispatch(order({}), board([ret, out]))?.id).toBe("d1");
  });

  it("uses the dispatch cash amount, else items plus delivery fee", () => {
    expect(cashAmountNgwee(order({}), dispatch({}))).toBe(45_000);
    expect(cashAmountNgwee(order({}), null)).toBe(45_000);
  });
});

describe("needsCashFinish", () => {
  const booking = (state: string, missing: string[] = []) => ({ state, missing });

  it("is true only when the server says the booking is incomplete", () => {
    expect(needsCashFinish(order({ cod_booking: booking("incomplete", ["release"]) }))).toBe(true);
    expect(needsCashFinish(order({ cod_booking: booking("complete") }))).toBe(false);
    expect(needsCashFinish(order({ cod_booking: null }))).toBe(false);
    // Cash booked early on an order still on its way is not finished before delivery.
    expect(
      needsCashFinish(order({ status: "shipped", cod_booking: booking("incomplete", ["release"]) })),
    ).toBe(false);
    expect(needsCashFinish(order({}))).toBe(false);
  });

  it("is false for a prepaid order whatever the flag says", () => {
    expect(needsCashFinish(order({ cod: false, cod_booking: booking("incomplete") }))).toBe(false);
  });
});

describe("canOfferCashBooking", () => {
  const board = (dispatches: Dispatch[]) => ({ dispatches }) as unknown as Board;

  it("is hidden while the dispatch board has not loaded or failed to load", () => {
    expect(canOfferCashBooking(order({}), null)).toBe(false);
  });

  it("is offered once the board loaded and the order needs booking", () => {
    expect(canOfferCashBooking(order({}), board([]))).toBe(true);
    expect(canOfferCashBooking(order({}), board([dispatch({})]))).toBe(true);
  });

  it("stays hidden for an unresolved door payment even with the board loaded", () => {
    const pending = board([dispatch({ door_payment_state: "pending" })]);
    expect(canOfferCashBooking(order({}), pending)).toBe(false);
  });
});
