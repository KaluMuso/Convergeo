import { afterEach, describe, expect, it } from "vitest";

import { draftToPayload, toInstanceDraft } from "../_components/instance-editor";

import { fromLusakaInput, toLusakaInput } from "./event-time";

const zone = process.env.TZ;
afterEach(() => {
  process.env.TZ = zone;
});

describe("event times are Lusaka time", () => {
  it.each(["UTC", "Africa/Lusaka", "America/New_York"])(
    "survives opening and saving on a phone set to %s",
    (tz) => {
      process.env.TZ = tz;
      const saved = {
        id: "date",
        starts_at: "2026-09-12T16:00:00+00:00",
        ends_at: "2026-09-12T22:30:00+00:00",
        capacity: 50,
      };
      const draft = toInstanceDraft(saved);
      expect([draft.startsAt, draft.endsAt]).toEqual(["2026-09-12T18:00", "2026-09-13T00:30"]);
      expect(draftToPayload([draft])).toEqual([
        {
          id: "date",
          starts_at: "2026-09-12T16:00:00.000Z",
          ends_at: "2026-09-12T22:30:00.000Z",
          capacity: 50,
        },
      ]);
    },
  );

  it("leaves an empty field empty", () => {
    expect(toLusakaInput(null)).toBe("");
    expect(toLusakaInput("not a date")).toBe("");
    expect(fromLusakaInput("2026-01-01T00:30")).toBe("2025-12-31T22:30:00.000Z");
  });
});
