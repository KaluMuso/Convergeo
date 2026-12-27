import { describe, expect, it } from "vitest";

import catalog from "../../../packages/i18n/messages/en/catalog.json";

import {
  deliveryPromise as promiseOrNull,
  daysToFirstDispatch,
  estimateDelivery,
  estimateReadyDate as readyDateOrNull,
  formatDeliveryEstimate,
  formatEstimateDate,
  lusakaHour,
} from "./delivery-estimate";
import { commonOpenDays, shopConfirmsDay } from "./shop-open-days";
import { isPublicHoliday } from "./zambia-holidays";

function must<T>(value: T | null): T {
  if (value === null) throw new Error("expected a value, got null (the shop confirms the day)");
  return value;
}
const deliveryPromise = (...args: Parameters<typeof promiseOrNull>) => must(promiseOrNull(...args));
const estimateReadyDate = (...args: Parameters<typeof readyDateOrNull>) =>
  must(readyDateOrNull(...args));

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

  it("stocked delivery arrives the next working day at any hour, never today", () => {
    expect(formatDeliveryEstimate(estimateDelivery(base, morning), labels)).toBe(
      "Delivery in Lusaka tomorrow",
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

describe("delivery promise: always the next working day", () => {
  // 2026-11-18 is a Wednesday. Lusaka is UTC+2.
  it("is tomorrow whatever the hour, never today", () => {
    for (const iso of ["2026-11-18T06:00:00Z", "2026-11-18T11:59:00Z", "2026-11-18T12:01:00Z"]) {
      expect(deliveryPromise(new Date(iso), "home")).toEqual({
        day: "tomorrow",
        date: "2026-11-19",
        windowStart: "12:00",
        windowEnd: "14:30",
      });
    }
  });

  it("work addresses are delivered inside office hours, even in rain", () => {
    const work = deliveryPromise(new Date("2026-11-18T11:00:00Z"), "work", true);
    expect(work.windowStart).toBe("12:00");
    expect(work.windowEnd).toBe("15:00");
    const home = deliveryPromise(new Date("2026-11-18T11:00:00Z"), "home", true);
    expect(home.windowEnd).toBe("15:00");
  });

  it("weekends: Saturday round for homes, Monday for work, Sunday none", () => {
    // Friday 20 Nov 2026.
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

  it("a Saturday morning order is not promised the same Saturday window", () => {
    expect(deliveryPromise(new Date("2026-11-21T06:00:00Z"), "home")).toMatchObject({
      day: "later",
      date: "2026-11-23",
      windowStart: "12:00",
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

describe("product page on a Friday: homes get Saturday, offices wait for Monday", () => {
  const stocked = {
    deliveryAvailable: true,
    pickupAvailable: true,
    fulfilmentMode: "stocked",
    inStock: true,
  } as const;
  const at = (iso: string) => new Date(`${iso}T07:00:00Z`); // 09:00 Lusaka

  it("a Friday shows both ends instead of tomorrow (Saturday homes, Monday offices)", () => {
    const estimate = estimateDelivery(stocked, at("2026-12-18"));
    expect(estimate).toEqual({ kind: "delivery", when: "days", min: 1, max: 3 });
    const text = formatDeliveryEstimate(estimate, {
      deliveryToday: catalog.delivery.deliveryToday,
      deliveryTomorrow: catalog.delivery.deliveryTomorrow,
      deliveryDays: catalog.delivery.deliveryDays,
      pickupToday: catalog.delivery.pickupToday,
      pickupTomorrow: catalog.delivery.pickupTomorrow,
      pickupDays: catalog.delivery.pickupDays,
    });
    expect(text).not.toMatch(/tomorrow|today/i);
    // Checkout gives a home address the first end and an office the last end.
    expect(deliveryPromise(at("2026-12-18"), "home")?.date).toBe("2026-12-19");
    expect(deliveryPromise(at("2026-12-18"), "work")?.date).toBe("2026-12-21");
  });

  it("Monday to Thursday still say tomorrow", () => {
    for (const day of ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]) {
      expect(estimateDelivery(stocked, at(day))).toEqual({ kind: "delivery", when: "tomorrow" });
    }
  });

  it("a shop closed on Saturdays has the same day for homes and offices", () => {
    const openDays = ["mon", "tue", "wed", "thu", "fri"];
    const estimate = estimateDelivery({ ...stocked, openDays }, at("2026-12-18"));
    expect(estimate).toMatchObject({ kind: "delivery", when: "days", min: 3 });
  });

  it("pickup and made-to-order estimates do not change on a Friday", () => {
    expect(estimateDelivery({ ...stocked, deliveryAvailable: false }, at("2026-12-18"))).toEqual({
      kind: "pickup",
      when: "today",
    });
    const made = estimateDelivery(
      { ...stocked, fulfilmentMode: "made_to_order", leadTimeDays: 2 },
      at("2026-12-18"),
    );
    expect(made).toMatchObject({ kind: "delivery", when: "days" });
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

  it("Christmas Eve morning: delivery skips the 25th (never today)", () => {
    expect(estimateDelivery(stocked, at("2026-12-24"))?.when).toBe("days");
    expect(
      estimateDelivery(
        { ...stocked, deliveryAvailable: false, pickupAvailable: true },
        at("2026-12-24"),
      ),
    ).toEqual({ kind: "pickup", when: "today" });
  });

  it("Christmas Eve after the cut-off waits for the 26th, range end skips Sunday", () => {
    const now = new Date("2026-12-24T13:00:00Z"); // 15:00 Lusaka
    expect(estimateDelivery(stocked, now)).toEqual({
      kind: "delivery",
      when: "days",
      min: 2,
      max: 4,
    });
  });

  it("on Christmas Day the product page line, in the real English words, never says today", () => {
    const text = formatDeliveryEstimate(estimateDelivery(stocked, at("2026-12-25")), {
      deliveryToday: catalog.delivery.deliveryToday,
      deliveryTomorrow: catalog.delivery.deliveryTomorrow,
      deliveryDays: catalog.delivery.deliveryDays,
      pickupToday: catalog.delivery.pickupToday,
      pickupTomorrow: catalog.delivery.pickupTomorrow,
      pickupDays: catalog.delivery.pickupDays,
    });
    // Friday: Saturday for homes, Monday for offices (Sunday has no delivery).
    expect(text).toBe("Lusaka delivery in 1–3 days");
    expect(text).not.toMatch(/today/i);
  });

  it("Christmas Day itself is not a dispatch day (Saturday the 26th is for homes, offices wait for Monday)", () => {
    expect(estimateDelivery(stocked, at("2026-12-25"))).toEqual({
      kind: "delivery",
      when: "days",
      min: 1,
      max: 3,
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
      max: 4, // Tuesday 29 December is a holiday, so the range ends on Wednesday
    });
  });

  it("a shop closed on Wednesdays does not promise a Wednesday dispatch", () => {
    const openDays = ["mon", "tue", "thu", "fri", "sat"];
    const wed = at("2026-12-23");
    expect(estimateDelivery({ ...stocked, openDays }, wed)).toEqual({
      kind: "delivery",
      when: "tomorrow",
    });
    expect(estimateDelivery(stocked, wed)).toEqual({ kind: "delivery", when: "tomorrow" });
  });

  it("unknown hours (missing) count as open Monday to Saturday; an empty list promises nothing", () => {
    const wed = at("2026-12-23");
    expect(estimateDelivery({ ...stocked, openDays: undefined }, wed)?.when).toBe("tomorrow");
    expect(estimateDelivery({ ...stocked, openDays: null }, wed)?.when).toBe("tomorrow");
    expect(estimateDelivery({ ...stocked, openDays: [] }, wed)).toBeNull();
  });

  it("the made-to-order ready date also starts on a working day", () => {
    const ready = estimateReadyDate({ kind: "pickup", leadTimeDays: 1 }, at("2026-12-25"));
    // 25 Dec is a holiday, 26 Dec dispatches, a 1 day lead lands on Sunday 27 Dec: rolls to Monday.
    expect(ready.toISOString().slice(0, 10)).toBe("2026-12-28");
  });

  it("a ready date never lands on a Sunday or a holiday", () => {
    for (const day of ["2026-12-23", "2026-12-24", "2026-12-26", "2026-12-30"]) {
      const ready = estimateReadyDate({ kind: "delivery", leadTimeDays: 1 }, at(day));
      const iso = ready.toISOString().slice(0, 10);
      expect(ready.getUTCDay()).not.toBe(0);
      expect(isPublicHoliday(iso)).toBe(false);
    }
  });

  it("a made-to-order range starts on a working day", () => {
    const est = estimateDelivery(
      { ...stocked, fulfilmentMode: "made_to_order", leadTimeDays: 1 },
      at("2026-12-24"),
    );
    // dispatch today (24th), +1 lead = 25th holiday -> 26th (2 days out); range end 27th (Sunday) -> 28th
    expect(est).toEqual({ kind: "delivery", when: "days", min: 2, max: 4 });
  });

  it("a shop that publishes only Sundays promises nothing", () => {
    expect(estimateDelivery({ ...stocked, openDays: ["sun"] }, at("2026-12-23"))).toBeNull();
  });
});

describe("deliveryPromise on public holidays (mirrors the API)", () => {
  const lusaka = (iso: string) => new Date(`${iso}Z`);
  it("Christmas Day morning is not delivered today", () => {
    const promise = deliveryPromise(lusaka("2026-12-25T07:00:00"), "home");
    expect(promise.date).toBe("2026-12-26");
    expect(promise.day).toBe("tomorrow");
    expect([promise.windowStart, promise.windowEnd]).toEqual(["11:00", "14:00"]);
  });

  it("Christmas Eve after 14:00 skips the holiday", () => {
    const home = deliveryPromise(lusaka("2026-12-24T13:00:00"), "home");
    expect(home.date).toBe("2026-12-26");
    const work = deliveryPromise(lusaka("2026-12-24T13:00:00"), "work");
    expect(work.date).toBe("2026-12-28");
    expect(work.day).toBe("later");
  });

  it("Christmas Eve morning is promised the next working day, not today", () => {
    expect(deliveryPromise(lusaka("2026-12-24T07:00:00"), "home").date).toBe("2026-12-26");
  });
});

describe("shop closed days in the checkout promise and made-to-order dates", () => {
  const lusaka = (iso: string) => new Date(`${iso}Z`);
  const monToFri = ["mon", "tue", "wed", "thu", "fri"];
  const noWednesday = ["mon", "tue", "thu", "fri", "sat"];

  it("a shop closed on Wednesday is not promised delivery on Wednesday", () => {
    // Wed 11 Nov 2026, 09:00 Lusaka: without hours the promise is tomorrow (Thursday).
    expect(deliveryPromise(lusaka("2026-11-11T07:00:00"), "home").date).toBe("2026-11-12");
    const promise = deliveryPromise(lusaka("2026-11-11T07:00:00"), "home", false, noWednesday);
    expect(promise.date).toBe("2026-11-12");
    expect(promise.day).toBe("tomorrow");
    expect([promise.windowStart, promise.windowEnd]).toEqual(["12:00", "14:30"]);
  });

  it("skips a closed Saturday and Sunday and lands on Monday", () => {
    // Fri 13 Nov 2026, 15:00 Lusaka: normally the Saturday window for a home.
    expect(deliveryPromise(lusaka("2026-11-13T13:00:00"), "home").date).toBe("2026-11-14");
    const promise = deliveryPromise(lusaka("2026-11-13T13:00:00"), "home", false, monToFri);
    expect(promise.date).toBe("2026-11-16");
    expect(promise.day).toBe("later");
    expect([promise.windowStart, promise.windowEnd]).toEqual(["12:00", "14:30"]);
  });

  it("skips a closed next day", () => {
    // Wed 11 Nov 2026, 15:00 Lusaka, shop shut on Thursday: Friday is the first open day.
    const noThursday = ["mon", "tue", "wed", "fri", "sat"];
    const promise = deliveryPromise(lusaka("2026-11-11T13:00:00"), "home", false, noThursday);
    expect(promise.date).toBe("2026-11-13");
  });

  it("promises no day when the hours leave none (Sunday only): the shop confirms", () => {
    const wed = lusaka("2026-11-11T07:00:00");
    expect(promiseOrNull(wed, "home", false, ["sun"])).toBeNull();
    expect(promiseOrNull(wed, "home", false, [])).toBeNull();
    expect(promiseOrNull(wed, "home")).not.toBeNull();
  });

  it("a made-to-order pickup is never ready on a day the shop is closed", () => {
    // Mon 2 Nov 2026, 09:00, 5 day lead: Saturday 7 Nov, but the shop is open Monday to Friday.
    const now = lusaka("2026-11-02T07:00:00");
    const input = {
      ...base,
      deliveryAvailable: false,
      fulfilmentMode: "made_to_order",
      leadTimeDays: 5,
    };
    expect(estimateDelivery(input, now)).toEqual({ kind: "pickup", when: "days", min: 5, max: 7 });
    expect(estimateDelivery({ ...input, openDays: monToFri }, now)).toEqual({
      kind: "pickup",
      when: "days",
      min: 7,
      max: 8,
    });
    const ready = estimateReadyDate({ kind: "pickup", leadTimeDays: 5, openDays: monToFri }, now);
    expect(ready.toISOString().slice(0, 10)).toBe("2026-11-09");
  });

  it("hours that allow no delivery day never freeze the promise and promise no day", () => {
    // Saturday only with a work address: nobody delivers to work on a Saturday. Mon 4 Jan 2027
    // 09:00 must not say "today" either.
    for (const now of [lusaka("2026-11-11T07:00:00"), lusaka("2027-01-04T07:00:00")]) {
      expect(promiseOrNull(now, "work", false, ["sat"])).toBeNull();
      expect(promiseOrNull(now, "work", false, ["sat", "sun"])).toBeNull();
    }
    // A home address still gets the Saturday.
    expect(promiseOrNull(lusaka("2027-01-04T07:00:00"), "home", false, ["sat"])?.date).toBe(
      "2027-01-09",
    );
  });

  it("shops that share no open day promise no day and no ready date", () => {
    // One shop Mon and Tue, one shop Fri, ordered Wed 30 Dec 2026 15:00.
    const days = commonOpenDays([["mon", "tue"], ["fri"]]);
    expect(days).toEqual([]);
    const now = lusaka("2026-12-30T15:00:00");
    expect(promiseOrNull(now, "home", false, days)).toBeNull();
    expect(readyDateOrNull({ kind: "delivery", leadTimeDays: 2, openDays: days }, now)).toBeNull();
    expect(daysToFirstDispatch(now, days)).toBeNull();
  });

  it("a Sunday only shop gets no ready date at checkout review", () => {
    // Tue 1 Dec 2026: pickup used to read 4 Dec and delivery 5 Dec.
    const now = lusaka("2026-12-01T07:00:00");
    for (const kind of ["pickup", "delivery"] as const) {
      expect(readyDateOrNull({ kind, leadTimeDays: 2, openDays: ["sun"] }, now)).toBeNull();
    }
    expect(shopConfirmsDay(["sun"])).toBe(true);
    expect(shopConfirmsDay([])).toBe(true);
    expect(shopConfirmsDay(null)).toBe(false);
    expect(shopConfirmsDay(["mon"])).toBe(false);
  });

  it("a made-to-order date is never a Sunday, a holiday or a closed day, even for one-day shops", () => {
    const hourSets = [["fri"], ["sat"], ["mon"], ["sun"], ["sat", "sun"], ["tue", "thu"]];
    const starts = ["2026-12-11T12:00:00Z", "2027-12-22T07:00:00Z", "2028-01-01T07:00:00Z"];
    for (const openDays of hourSets) {
      const usable = openDays.some((day) => day !== "sun");
      for (const start of starts) {
        for (const kind of ["pickup", "delivery"] as const) {
          const ready = readyDateOrNull({ kind, leadTimeDays: 1, openDays }, new Date(start));
          if (!usable) {
            expect(ready, `${openDays} ${start}`).toBeNull();
            continue;
          }
          if (ready === null) throw new Error(`no date for ${openDays} ${start}`);
          const iso = ready.toISOString().slice(0, 10);
          expect(ready.getUTCDay(), `${openDays} ${start}`).not.toBe(0);
          expect(isPublicHoliday(iso), `${openDays} ${start}`).toBe(false);
          if (usable) {
            const key = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][ready.getUTCDay()]!;
            expect(openDays, `${openDays} ${start}`).toContain(key);
          }
        }
      }
    }
  });
});
