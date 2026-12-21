import { describe, expect, it } from "vitest";

import { eventStartsBeforeToday } from "./event-start";

const NOW = new Date("2026-12-21T14:00:00.000Z");

describe("eventStartsBeforeToday", () => {
  it("treats 19 Jun this year as already passed", () => {
    expect(eventStartsBeforeToday("2026-06-19T18:00:00+02:00", NOW)).toBe(true);
  });

  it("keeps 19 Jun next year", () => {
    expect(eventStartsBeforeToday("2027-06-19T18:00:00+02:00", NOW)).toBe(false);
  });

  it("keeps an event that started earlier today", () => {
    expect(eventStartsBeforeToday("2026-12-21T08:00:00+02:00", NOW)).toBe(false);
  });
});
