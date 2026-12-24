import { describe, expect, it } from "vitest";

import {
  deliveryPromise,
  estimateDelivery,
  estimateReadyDate,
  formatDeliveryEstimate,
  formatEstimateDate,
  lusakaHour,
} from "./delivery-estimate";

const labels = {
  deliveryToday: "Delivery in Lusaka today",
  deliveryTomorrow: "Delivery in Lusaka tomorrow",
  deliveryDays: "Delivery in Lusaka in {min}–{max} days",
  pickupToday: "Pickup today",
  pickupTomorrow: "Pickup tomorrow",
  pickupDays: "Pickup in {min}–{max} days",
};
// 09:00 and 16:00 Lusaka (UTC+2).
const morning = new Date("2026-11-09T07:00:00Z");
const evening = new Date("2026-11-09T14:00:00Z");
const base = { deliveryAvailable: true, pickupAvailable: true, inStock: true };

describe("delivery estimate (Africa/Lusaka)", () => {
  it("reads the Lusaka clock", () => {
    expect(lusakaHour(morning)).toBe(9);
    expect(lusakaHour(evening)).toBe(16);
  });

  it("stocked delivery before the 14:00 cut-off lands today, after it tomorrow", () => {
    expect(formatDeliveryEstimate(estimateDelivery(base, morning), labels)).toBe(
      "Delivery in Lusaka today",
    );
    expect(formatDeliveryEstimate(estimateDelivery(base, evening), labels)).toBe(
      "Delivery in Lusaka tomorrow",
    );
  });

  it("pickup-only stock is ready today before cut-off", () => {
    const est = estimateDelivery({ ...base, deliveryAvailable: false }, morning);
    expect(formatDeliveryEstimate(est, labels)).toBe("Pickup today");
  });

  it("made-to-order adds the lead time as a range", () => {
    const est = estimateDelivery(
      {
        ...base,
        deliveryAvailable: false,
        fulfilmentMode: "made_to_order",
        leadTimeDays: 2,
      },
      morning,
    );
    expect(formatDeliveryEstimate(est, labels)).toBe("Pickup in 2–3 days");
  });

  it("returns nothing for out-of-stock or no fulfilment", () => {
    expect(estimateDelivery({ ...base, inStock: false }, morning)).toBeNull();
    expect(
      estimateDelivery({ ...base, deliveryAvailable: false, pickupAvailable: false }, morning),
    ).toBeNull();
  });
});

describe("made-to-order estimated date (Africa/Lusaka)", () => {
  it("adds the lead time to today for pickup before the 14:00 cut-off", () => {
    const date = estimateReadyDate({ kind: "pickup", leadTimeDays: 7 }, morning);
    expect(formatEstimateDate(date, "en")).toContain("16 Nov");
  });

  it("adds one day for delivery", () => {
    const date = estimateReadyDate({ kind: "delivery", leadTimeDays: 7 }, morning);
    expect(formatEstimateDate(date, "en")).toContain("17 Nov");
  });

  it("starts the next day when ordered after the cut-off", () => {
    const date = estimateReadyDate({ kind: "pickup", leadTimeDays: 7 }, evening);
    expect(formatEstimateDate(date, "en")).toContain("17 Nov");
  });

  it("never returns a date before tomorrow for a zero or fractional lead time", () => {
    const date = estimateReadyDate({ kind: "pickup", leadTimeDays: 0 }, morning);
    expect(formatEstimateDate(date, "en")).toContain("10 Nov");
  });

  it("formats bem and nya with the Zambian English calendar", () => {
    const date = estimateReadyDate({ kind: "pickup", leadTimeDays: 7 }, morning);
    expect(formatEstimateDate(date, "bem")).toBe(formatEstimateDate(date, "en"));
  });
});

describe("delivery promise: Order before 2 pm, get it today", () => {
  // 2026-11-18 is a Wednesday. Lusaka is UTC+2.
  it("13:59 Lusaka is today, 14:01 is tomorrow", () => {
    const before = deliveryPromise(new Date("2026-11-18T11:59:00Z"), "home");
    const after = deliveryPromise(new Date("2026-11-18T12:01:00Z"), "home");
    expect(before).toEqual({
      day: "today",
      date: "2026-11-18",
      windowStart: "17:00",
      windowEnd: "19:30",
    });
    expect(after).toEqual({
      day: "tomorrow",
      date: "2026-11-19",
      windowStart: "12:00",
      windowEnd: "14:30",
    });
  });

  it("work addresses are delivered inside office hours, even in rain", () => {
    const work = deliveryPromise(new Date("2026-11-18T11:00:00Z"), "work", true);
    expect(work.windowStart).toBe("15:00");
    expect(work.windowEnd).toBe("16:45");
    const home = deliveryPromise(new Date("2026-11-18T11:00:00Z"), "home", true);
    expect(home.windowEnd).toBe("20:00");
  });

  it("weekends: Saturday round for homes, Monday for work, Sunday none", () => {
    expect(deliveryPromise(new Date("2026-11-20T13:00:00Z"), "home")).toMatchObject({
      day: "tomorrow",
      windowStart: "11:00",
    });
    expect(deliveryPromise(new Date("2026-11-20T13:00:00Z"), "work")).toMatchObject({
      day: "later",
      date: "2026-11-23",
    });
    expect(deliveryPromise(new Date("2026-11-22T07:00:00Z"), "home")).toMatchObject({
      day: "tomorrow",
      date: "2026-11-23",
    });
  });
});

describe("Lusaka clock arithmetic (fixed UTC+2)", () => {
  it("rolls past midnight into the next Lusaka day (Sunday has no delivery, so Monday)", () => {
    // 23:30 UTC Sat 5 Dec = 01:30 Sun 6 Dec in Lusaka.
    const now = new Date("2026-12-05T23:30:00Z");
    expect(lusakaHour(now)).toBe(1);
    expect(deliveryPromise(now, "home").date).toBe("2026-12-07");
  });

  it("matches Intl for the Lusaka hour across a full day", () => {
    const fmt = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Africa/Lusaka",
      hour: "2-digit",
      hourCycle: "h23",
    });
    for (let h = 0; h < 24; h += 1) {
      const now = new Date(Date.UTC(2026, 11, 5, h, 17));
      expect(lusakaHour(now)).toBe(Number.parseInt(fmt.format(now), 10) % 24);
    }
  });
});

describe("no dispatch on Sundays, public holidays or shop-closed days", () => {
  const stocked = {
    deliveryAvailable: true,
    pickupAvailable: true,
    fulfilmentMode: "stocked",
    inStock: true,
  } as const;
  // Lusaka is UTC+2, so 07:00Z is 09:00 on the same Lusaka date.
  const at = (iso: string) => new Date(`${iso}T07:00:00Z`);

  it("Christmas Eve morning still dispatches today", () => {
    expect(estimateDelivery(stocked, at("2026-12-24"))).toEqual({
      kind: "delivery",
      when: "today",
    });
  });

  it("Christmas Eve after the cut-off waits for the 26th, two days out", () => {
    const now = new Date("2026-12-24T13:00:00Z"); // 15:00 Lusaka
    expect(estimateDelivery(stocked, now)).toEqual({
      kind: "delivery",
      when: "days",
      min: 2,
      max: 3,
    });
  });

  it("Christmas Day itself is not a dispatch day (Saturday the 26th is, so tomorrow)", () => {
    expect(estimateDelivery(stocked, at("2026-12-25"))).toEqual({
      kind: "delivery",
      when: "tomorrow",
    });
  });

  it("a Sunday morning promises nothing today", () => {
    expect(estimateDelivery(stocked, at("2026-12-27"))?.when).not.toBe("today");
  });

  it("Saturday afternoon skips Sunday and lands on Monday", () => {
    const now = new Date("2026-12-26T13:00:00Z"); // Sat 15:00 Lusaka
    expect(estimateDelivery(stocked, now)).toEqual({
      kind: "delivery",
      when: "days",
      min: 2,
      max: 3,
    });
  });

  it("a shop closed on Wednesdays does not promise a Wednesday dispatch", () => {
    const openDays = ["mon", "tue", "thu", "fri", "sat"];
    const wed = at("2026-12-23");
    expect(estimateDelivery({ ...stocked, openDays }, wed)).toEqual({
      kind: "delivery",
      when: "tomorrow",
    });
    expect(estimateDelivery(stocked, wed)).toEqual({ kind: "delivery", when: "today" });
  });

  it("unknown hours (empty or missing) count as open Monday to Saturday", () => {
    const wed = at("2026-12-23");
    expect(estimateDelivery({ ...stocked, openDays: [] }, wed)?.when).toBe("today");
    expect(estimateDelivery({ ...stocked, openDays: null }, wed)?.when).toBe("today");
  });

  it("the made-to-order ready date also starts on a working day", () => {
    const ready = estimateReadyDate({ kind: "pickup", leadTimeDays: 1 }, at("2026-12-25"));
    expect(ready.toISOString().slice(0, 10)).toBe("2026-12-27");
  });
});
