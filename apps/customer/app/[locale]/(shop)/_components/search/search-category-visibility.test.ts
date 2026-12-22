import { describe, expect, it } from "vitest";

import { isPilotSearchCategoryVisible } from "./search-category-visibility";

const closed = { services: false, events: false };
const open = { services: true, events: true };

describe("isPilotSearchCategoryVisible", () => {
  it("hides event ticket categories while events are off", () => {
    expect(isPilotSearchCategoryVisible("event-tickets", closed)).toBe(false);
    expect(isPilotSearchCategoryVisible("event-tickets/free-rsvp", closed)).toBe(false);
    expect(isPilotSearchCategoryVisible("event-tickets/workshops-education", closed)).toBe(false);
    expect(isPilotSearchCategoryVisible("event-tickets", open)).toBe(true);
  });

  it("hides a top-level service category and keeps the hardware product", () => {
    expect(isPilotSearchCategoryVisible("plumbing", closed)).toBe(false);
    expect(isPilotSearchCategoryVisible("services/plumbing", closed)).toBe(false);
    expect(isPilotSearchCategoryVisible("light-hardware/plumbing", closed)).toBe(true);
    expect(isPilotSearchCategoryVisible("plumbing", open)).toBe(true);
  });
});
